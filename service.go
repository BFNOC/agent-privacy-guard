package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"io"
	"net"
	"os"
	"os/signal"
	"strconv"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

const maxWords = 256 << 10
const socketPath = "/ipc/filter.sock"
const maxWait = 120 * time.Second

// A connection carries exactly one frame. Only read the payload after
// reserving a worker, so a queue of 64 images never allocates 64 x 16 MiB.
type service struct {
	text, images, queue chan struct{}
	listener            *net.UnixListener
	idle                atomic.Int64
	started             time.Time
	last                atomic.Int64
	active              atomic.Int32
}

func (s *service) acquire(mode byte) (func(), bool) {
	workers := s.text
	if mode != 'T' && mode != 'N' {
		workers = s.images
	}
	release := func() { <-workers }
	select {
	case workers <- struct{}{}:
		return release, true
	default:
	}
	select {
	case s.queue <- struct{}{}:
		defer func() { <-s.queue }()
	default:
		return nil, false
	}
	timer := time.NewTimer(maxWait)
	defer timer.Stop()
	select {
	case workers <- struct{}{}:
		return release, true
	case <-timer.C:
		return nil, false
	}
}

func respond(w io.Writer, data []byte, problem string) bool {
	head := [9]byte{'A', 'P', 'G', '1', 'Y'}
	if problem != "" {
		head[4] = 'N'
		data = []byte(problem)
	}
	binary.BigEndian.PutUint32(head[5:], uint32(len(data)))
	if _, err := w.Write(head[:]); err != nil {
		return false
	}
	_, err := w.Write(data)
	return err == nil
}

func (s *service) control(mode byte, w io.Writer) bool {
	if mode == 'R' {
		s.idle.Store(0)
	}
	if mode == 'X' {
		s.listener.Close()
	}
	state, _ := json.Marshal(map[string]int64{
		"idle_seconds": s.idle.Load(),
		"text_workers": int64(cap(s.text)), "image_workers": int64(cap(s.images)),
		"queue_limit": int64(cap(s.queue)), "queued": int64(len(s.queue)),
		"active": int64(len(s.text) + len(s.images)),
	})
	return respond(w, state, "")
}

// Header: magic, operation, dictionary length, input length (uint32 BE).
// APG2 prefixes the dictionary with a bounded line of disabled categories.
// A socket client waits for '+' before writing any body. Pipe mode needs no handshake.
func exchange(r io.Reader, w io.Writer, s *service) bool {
	var head [13]byte
	if _, err := io.ReadFull(r, head[:]); err != nil {
		return false
	}
	custom := string(head[:4]) == "APG2"
	if !custom && string(head[:4]) != "APG1" {
		return false
	}
	mode := head[4]
	words := binary.BigEndian.Uint32(head[5:9])
	size := binary.BigEndian.Uint32(head[9:])
	if !custom && s != nil && (mode == '?' || mode == 'R' || mode == 'X') && words == 0 && size == 0 {
		return s.control(mode, w)
	}
	const maxPolicy = 256
	if words > maxWords+maxPolicy || (!custom && words > maxWords) || size == 0 || size > maxImage {
		return false
	}
	switch mode {
	case 'N':
		if size > 3<<20 {
			return false
		}
	case 'T':
		if size > maxText {
			return false
		}
	case 'S':
		if words == 0 {
			return false
		}
	case 'C':
		if custom || words != 0 {
			return false
		}
	case 'I', 'P':
	default:
		return false
	}
	if s != nil {
		defer func() { s.last.Store(int64(time.Since(s.started))) }()
		release, ok := s.acquire(mode)
		if !ok {
			io.WriteString(w, "-")
			return false
		}
		defer release()
		conn := w.(net.Conn)
		timeout := 20 * time.Second
		if mode != 'T' && mode != 'N' {
			timeout = 120 * time.Second
		}
		conn.SetDeadline(time.Now().Add(timeout))
		if _, err := io.WriteString(w, "+"); err != nil {
			return false
		}
	}
	list, data := make([]byte, words), make([]byte, size)
	if _, err := io.ReadFull(r, list); err != nil {
		return false
	}
	if _, err := io.ReadFull(r, data); err != nil {
		return false
	}
	var disabled string
	if custom {
		i := bytes.IndexByte(list, '\n')
		if i <= 0 || i >= maxPolicy || len(list)-i-1 > maxWords || (mode == 'S' && i+1 == len(list)) {
			return false
		}
		disabled, list = string(list[:i]), list[i+1:]
	}
	out, problem := process(mode, list, data, disabled)
	if conn, ok := w.(net.Conn); ok {
		conn.SetWriteDeadline(time.Now().Add(30 * time.Second))
	}
	return respond(w, out, problem)
}

func bounded(v string, lo, hi int) int {
	n, err := strconv.Atoi(v)
	if err != nil || n < lo || n > hi {
		stop("invalid service limits")
	}
	return n
}

func (s *service) expired() bool {
	seconds := s.idle.Load()
	return seconds > 0 && s.active.Load() == 0 &&
		time.Since(s.started)-time.Duration(s.last.Load()) >= time.Duration(seconds)*time.Second
}

func serve(args []string) {
	idle := bounded(args[0], 0, 86400)
	s := &service{
		text:    make(chan struct{}, bounded(args[1], 1, 4)),
		images:  make(chan struct{}, bounded(args[2], 1, 2)),
		queue:   make(chan struct{}, bounded(args[3], 1, 256)),
		started: time.Now(),
	}
	s.idle.Store(int64(idle))
	// The launcher holds a per-user startup lock and binds a private directory.
	// The container name prevents two services from claiming the same socket.
	if f, err := os.Lstat(socketPath); err == nil && f.Mode()&os.ModeSocket != 0 {
		os.Remove(socketPath)
	}
	l, err := net.ListenUnix("unix", &net.UnixAddr{Name: socketPath, Net: "unix"})
	if err != nil {
		stop("cannot listen on local socket")
	}
	defer l.Close()
	if os.Chmod(socketPath, 0600) != nil {
		stop("cannot secure socket")
	}
	s.listener = l
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGTERM, os.Interrupt)
	go func() { <-signals; l.Close() }()
	var wg sync.WaitGroup
	defer wg.Wait()
	limit := int32(cap(s.queue) + cap(s.text) + cap(s.images) + 8)
	for !s.expired() {
		l.SetDeadline(time.Now().Add(time.Second))
		c, err := l.AcceptUnix()
		if err != nil {
			if e, ok := err.(net.Error); ok && e.Timeout() {
				continue
			}
			return
		}
		if s.active.Load() >= limit {
			c.Close()
			continue
		}
		s.active.Add(1)
		wg.Go(func() {
			defer func() {
				// Frequent status checks can keep AcceptUnix from timing out.
				if s.active.Add(-1) == 0 && s.expired() {
					l.Close()
				}
			}()
			defer c.Close()
			c.SetDeadline(time.Now().Add(10 * time.Second))
			exchange(c, c, s)
		})
	}
}
