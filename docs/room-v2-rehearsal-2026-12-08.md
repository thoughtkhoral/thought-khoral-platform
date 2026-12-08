# Room v2 rehearsal on 2026-12-08

Nine services ran in the disposable `thought-khoral-multi-513a368e` Compose
project. The base stack stayed on its existing ports. Alice and Bob signed
in through Keycloak Authorization Code with PKCE in separate headless
Chrome contexts and entered room `513a368e-a0db-4dda-b8ec-1f468006171b`.
Both workers reported healthy in the agent egress namespace. The Brief
Agent ran as UID 10026 and the Reference Agent as UID 10002.

## Acceptance observations

1. Both humans saw the admitted skills and the same eight ordered skill
   events for the main scenario after reload. The cards showed the
   requesting and executing participants.
2. Alice published brief `294ffcb1-ea81-4699-b7ec-e6aba4da9603`. Bob gave
   the Reference Agent only that event ID. The summary from task
   `bcb9d5f3-d163-45f8-915d-bc0e524c91b2` contained the unique marker
   from the brief, and its citation focused the original event.
3. Alice invoked `request-summary` on the Brief Agent. Parent task
   `3de122a5-6d78-4515-888b-c275031e1f59` produced one Reference Agent
   child `e61b5205-2de0-423d-97e5-9d76dbb0c253`. Both browsers showed
   the Brief Agent as requester and the Reference Agent as executor.
4. A targeted marker appeared for Alice and stayed out of Bob's live
   transcript and replay. Four durable worker receipt digests matched
   inputs containing only the authorized brief or the publication text.
   A separate attempt to delegate from the targeted message closed with
   a content-free failure, no Brief Agent receipt, and no child.
5. Two concurrent identical invocations returned parent
   `a17e7048-4f17-4302-9708-f74146b432cd` and produced one terminal child
   `3e5560e8-780e-4ddf-b50d-467067e4f0b1`. An unversioned v1 session
   received no v2 events or skill roster and successfully exercised a
   retained mention, human decision proposal, and Reference Agent task.
   The room gateway's store tests cover worker admission, one-hop refusal,
   and the separate human-only decision authorization.

## Source and image identities

| Source | Revision used |
| --- | --- |
| Workspace plan | `a6dfab970b0b54075876507714836a740fcf0f53` |
| Contracts release | `n2n-room-v2.0.0` at `dc62294477dbcb0dfc6ad671911db7269d59c08a` |
| Room gateway and database migrations | `888a9773c23b83d621d39b165a37581600138b56` |
| Agent gateway and both workers | `f2d5fa86dc59a177ab41d9bb94fdbe3e53ae59e5` |
| Workspace UI | `cb5c7035ba02e644d904095e7d096a4bccc4d868` |
| Platform | `100d7e59246559768dca92d58bb78d7de168936a` plus the local room v2 Compose, bootstrap, and packaging changes |

| Artifact | Local Podman image ID |
| --- | --- |
| PostgreSQL | `sha256:04d1e0f5c9954db03836ac7f60c1dc201736c457929d31c4114466fa7b0a2072` |
| Room gateway | `sha256:48fe28adb7bde4f07373d70214fe4215dd49a4dd55d932276241e939242007da` |
| Agent gateway | `sha256:7395d28551030f60b3cccd0dac7ff24388667458e4402cc90c9c251a8d0bfd54` |
| Brief Agent | `sha256:82c58f82a41d1d06d92480bf0eb6ac12c6c42f4632be81b690757460afa7c512` |
| Reference Agent | `sha256:228e9eaedc56fd34e268b9288d2407e01c3576efb82b606129dc89351a21e2a1` |
| Workspace UI and browser host | `sha256:5607a87354d5068092371a40ece38e714611b4d467ae8d69953e60f92d0ca228` |

The base Keycloak, memory engine, and egress images resolved to IDs starting
with `ae3ac511a734`, `1207b9b79c9c`, and `bded41f222de`, respectively.
The browser bootstrap checks, Compose checks, and agent egress regression
suite also passed.
