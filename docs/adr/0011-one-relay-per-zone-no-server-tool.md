# ADR-0011 — One relay per zone, and no tool run by the API provider

Status: IMPLEMENTED · Date: 2026-12-14 · Amends [ADR-0004](0004-credential-relay.md) ·
Amended by [ADR-0019](0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)

## Context

The relay checked the method and the path of a request, not its content. But some tools do not run in the container:
web search, web fetch, code execution and remote MCP servers run at the API provider. Through the relay they are a way
out of a container that has no network: a search query can carry what the session has read.

## Decision

- **Each zone has its own relay**, with its own list of allowed server tools: none for site editing, the web search for
  research.
- The relay **reads the request**: it refuses any typed tool outside that list, and the fields that make the provider
  reach other hosts (`mcp_servers`, `container`). A body it cannot read is refused.
- Site sessions are also started without the web tools, so that the model does not try. The relay is the barrier.

## Consequences

- "No way out" is true of the site zone, the provider's side included.
- Every request body is parsed, hence a limit on its size.
- The forbidden fields are a deny-list: a new one that reaches other hosts must be added. An allow-list would break at
  each update of Claude Code.

## Alternatives set aside

- **Turning the tools off in Claude Code only**: whatever runs in the container can call the relay by itself.
