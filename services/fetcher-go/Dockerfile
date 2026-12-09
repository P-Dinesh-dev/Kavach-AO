# Build context: services/fetcher-go only (keep it small; the remote host builds from this folder).
# The build stage runs gofmt, go vet and go test, so a failing test fails the image build.
FROM golang:1.24-alpine AS build
WORKDIR /src
ENV CGO_ENABLED=0
COPY go.mod ./
COPY *.go ./
RUN test -z "$(gofmt -l .)" || (echo "gofmt needed:" && gofmt -l . && exit 1)
RUN go vet ./...
RUN go test -count=1 ./...
RUN go build -trimpath -ldflags="-s -w" -o /out/fastfetch .

FROM gcr.io/distroless/static:nonroot
COPY --from=build /out/fastfetch /fastfetch
ENV FASTFETCH_ADDR=:8090
EXPOSE 8090
USER nonroot:nonroot
ENTRYPOINT ["/fastfetch"]
