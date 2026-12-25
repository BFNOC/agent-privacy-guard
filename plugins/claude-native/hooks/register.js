// This module only restores known dictionary labels while drawing a reply.
// Never rewrite a tool argument or the stored response with the original.
const withheld = "[Local privacy filter withheld content]"
const refused = { drop: "Local privacy check failed. Check /privacy and restart after changing the dictionary." }
const token = /\{\{TEMP_[a-z2-7]{16}\}\}/g

function newSession() {
  return { aliases: new Map(), labels: new Map(), dictionary: undefined }
}

async function filter($, state, texts, model = true) {
  if (state.contextFailed) throw Error("context check failed")
  const result = await $.process.run(["python3", "-IB", $.plugin.root + "/filter.py"], {
    stdin: JSON.stringify({ texts, model, dictionary: state.dictionary }), timeoutMs: 25000,
  })
  if (result.exitCode !== 0 || result.isStdoutTruncated) throw Error("filter unavailable")
  const { dictionary, rows } = JSON.parse(result.stdout)
  if (typeof dictionary !== "string" || !Array.isArray(rows) || rows.length !== texts.length ||
      (state.dictionary !== undefined && state.dictionary !== dictionary)) throw Error("invalid filter state")
  state.dictionary = dictionary
  const output = rows.map(([text, spans], i) => {
    if (typeof text !== "string" || (!text.trim() && texts[i].trim())) throw Error("invalid text")
    const chars = spans.length ? Array.from(texts[i]) : []
    const rename = new Map()
    for (const [tag, start, length] of spans) {
      const value = chars.slice(start, start + length).join("")
      if (!Number.isInteger(start) || !Number.isInteger(length) || start < 0 || length < 1 ||
          !value || start + length > chars.length || !/^\{\{TEMP_[a-z2-7]{16}\}\}$/.test(tag) ||
          !text.includes(tag) || texts[i].includes(tag) || state.labels.has(tag)) throw Error("invalid label")
      if (!state.aliases.has(value)) {
        if (state.aliases.size >= 4096) throw Error("session limit")
        state.aliases.set(value, tag)
        state.labels.set(tag, value)
      }
      rename.set(tag, state.aliases.get(value))
    }
    return text.replace(token, id => rename.get(id) || id)
  })
  return output
}

// Modify only API text blocks, preserving tool IDs and other pinned fields.
// A failed scan replaces the whole visible text with a constant.
function rewrite(blocks, transform) {
  return blocks.flatMap(block => {
    if (block.type === "text") return [{ ...block, text: transform(block.text) }]
    if (block.type === "tool_result") {
      const parts = block.content
      const content = typeof parts === "string" ? transform(parts)
        : Array.isArray(parts) ? rewrite(parts, transform) : withheld
      return [{ ...block, content }]
    }
    if (["image", "document", "audio"].includes(block.type)) return []
    return [block]
  })
}

export function register(on) {
  let state = newSession()
  on("session.start", async ($, e, next) => {
    state = newSession()
    await $.command.register({ name: "privacy", description: "Check the local privacy filter" })
    return next(e)
  })
  on("command.run", { command: "privacy" }, async ($, e) => {
    try {
      await filter($, state, ["APG local check"])
      return { text: "APG ready · " + (state.dictionary ? "dictionary loaded" : "no private dictionary") +
        " · labels in memory: " + state.labels.size, isTextDisplayOnly: true }
    } catch {
      return { text: "APG unavailable. Check Docker and dictionary, then restart.", isTextDisplayOnly: true }
    }
  })
  on("prompt.submit", async ($, e, next) => {
    if (e.attachments?.length) return { drop: "Attachments withheld. Review a masked copy separately." }
    const [text, ...context] = await filter($, state, [e.text, ...(e.context || [])])
    if ((e.command || e.isMeta) && text !== e.text) return refused
    return next({ ...e, text, ...(context.length ? { context } : {}) })
  }).catch(($, e, next) => next.called ? next(e) : refused)

  on("prompt.context", async ($, e, next) => {
    if (!e.blocks.length) return next(e)
    const safe = await filter($, state, e.blocks.map(b => b.text), false)
    return next({ ...e, blocks: e.blocks.map((b, i) => ({ ...b, text: safe[i] })) })
  }).catch(($, e, next) => {
    if (next.called) return next(e)
    state.contextFailed = true
    return { blocks: e.blocks.map(b => ({ ...b, text: withheld })) }
  })

  on("session.append", { door: ["tool-result", "tool-message", "attachment", "hook-context", "delivery", "compaction"] },
    async ($, e, next) => {
      const texts = []
      const original = e.message.content
      rewrite(original, text => { texts.push(text); return text })
      const safe = texts.length ? await filter($, state, texts, e.door === "tool-result") : []
      let i = 0
      const content = rewrite(original, () => safe[i++])
      return next({ ...e, message: { ...e.message, content } })
    }).catch(($, e, next) => {
      if (next.called) return next(e)
      return next({ ...e, message: { ...e.message, content: rewrite(e.message.content, () => withheld) } })
    })
  on("ui.render", { component: "AssistantMessage" }, ($, e, next) => {
    if (!state.labels.size || !e.props.text.includes("{{TEMP_")) return next(e)
    // Avoid inserting labels into Markdown links, HTML or URL targets.
    if (/[:][\/]|\]\s*[(\[]|[<>]|^\s*\[.*?\]:/m.test(e.props.text)) return next(e)
    const text = e.props.text.replace(token, id => state.labels.get(id) || id)
    return next({ ...e, props: { ...e.props, text } })
  })
}
