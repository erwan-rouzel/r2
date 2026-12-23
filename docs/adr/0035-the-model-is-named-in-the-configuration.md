# ADR-0035 — The model is named in the configuration, and changes with the images

Status: IMPLEMENTED · Date: 2026-12-21

## Context

Only web research named its model. The site sessions, the router and the judge took the default of Claude Code, which
depends on the plan and on the version: the sites were found to run on another family of models than the research, without
anyone having chosen it. The judge reads consent: what answers there should not change by surprise.

## Decision

- **`claude.model` names the model** of the site sessions, the router and the judge. `research.model` can name another one
  for research. Without either, Claude Code chooses, as before.
- **The configuration names a family (`opus`)**, not a dated model. The version of Claude Code pinned in the images says
  which model that is: a new one arrives with new images, tested and replayed with the real model (`bench/live.py`), and
  the former images are the way back.

## Consequences

- A new model is never taken up by itself: someone changes the pinned version, tests, and puts the images into service.
- The judge and the router, short calls, run on the same model as the sessions: a little dearer, and one model to test.

## Alternatives set aside

- **A full model name in the configuration**: a second place to keep in step with the images, since a version of Claude
  Code may not know the model.
- **Following each version of Claude Code automatically**: a change of model can change how a consent is read.
