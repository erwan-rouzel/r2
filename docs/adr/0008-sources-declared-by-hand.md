# ADR-0008 — Sources are declared by hand, one skill each, and the model chooses

Status: IMPLEMENTED · Date: 2026-12-14

## Context

Research must grow with new sources (hotels, trains, weather) without changing the agent, and without telling the
model how to work: trials showed that a role stating the objective beats an imposed method.

## Decision

- **Adding a source is data**: an API with a key is an entry in the configuration and a skill; a free source is a
  skill; an official connector (remote MCP server) is a line in the configuration. The admin adds them.
- **A skill describes its own source and no other**: what it gives, how reliable it is, what it costs. The role states
  once the general preference for free sources.
- The role names no tool. Skills are mounted read-only, and those shipped with Claude Code are turned off.

## Consequences

- A source can be removed without touching the others.
- The choice of source is the model's: it can be a poor one, and it is read in the gateway's log.

## Alternatives set aside

- **A catalogue of connectors built from the public registry**, with a trust filter and a nightly probe: it worked in a
  prototype, but a short list chosen by a person is safer than a filter over a registry open to all.
- **The provider's own MCP server for an API with a key**: the key would be in the container.
