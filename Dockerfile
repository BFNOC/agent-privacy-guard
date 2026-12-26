FROM golang:1.26.10-bookworm@sha256:632dff7351799a5a9954a48dc06670ade72ee44e8c351cdc0e5a57af2fea21af AS builder
WORKDIR /src
ENV GOTOOLCHAIN=local CGO_ENABLED=0 GOWORK=off
COPY go.mod go.sum ./
RUN go mod download && go mod verify
COPY main.go china.go china_test.go regions.txt image.go service.go models.lock.json ./
COPY internal/ ./internal/
ENV GOPROXY=off
RUN go test -mod=readonly ./internal/redact .
RUN go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o /out/filter .

FROM scratch AS runtime
ARG MAGPIE_LOCK
ARG MODELS_LOCK
ARG SOURCE_LOCK
LABEL org.opencontainers.image.source="https://github.com/BFNOC/agent-privacy-guard" \
      org.opencontainers.image.description="Offline text and screenshot redaction. Mount verified local weights at /models." \
      org.opencontainers.image.licenses="MIT" \
      io.github.bfnoc.protocol="APG1" \
      io.github.bfnoc.source-lock=$SOURCE_LOCK \
      io.github.bfnoc.magpie-lock=$MAGPIE_LOCK \
      io.github.bfnoc.models-lock=$MODELS_LOCK
COPY --chmod=0555 licenses/ /licenses/
COPY --chmod=0444 LICENSE THIRD_PARTY_NOTICES magpie.lock.json models.lock.json /licenses/
COPY --from=builder --chmod=0555 /out/filter /filter
USER 65532:65532
ENTRYPOINT ["/filter"]

FROM runtime AS offline
COPY --chmod=0555 models/ /models/
