# Game image thumbnails, with a clean cutover

This repository is the small service I would put in front of a game backend while moving image work from sharp/imgix. A player asset enters as an upload, becomes a responsive thumbnail, and gets a signed URL for the queue or live-event surface.

Infrai keeps the processing and hosting side under one key and one base URL. The service uses `INFRAI_API_KEY` for both. That is the architectural decision: one backend instead of four vendors, with the boundary visible in one Python file.

## The working path

`thumbnail_service.py` models three pieces of the product: `PlayerAsset`, `LiveEvent`, and `ModerationQueue`. The request is deliberately domain-shaped. `create_thumbnail` uploads the player asset, resizes it with a fixed fit policy, makes sure the storage bucket exists, then asks for a GET presign. The returned URL is the concrete handoff to the game backend.

The thumbnail decision is deterministic: a portrait asset gets a 320x180 canvas with `fit="cover"`; a landscape asset uses the same target and policy. The API response remains the source of the stored image, while the local decision is easy to test before a migration.

## Run the decision locally

Python 3.11+ and pytest are the only local requirements.

```bash
export INFRAI_API_KEY="your-key"
export INFRAI_BASE_URL="https://api.infrai.cc"
python3 src/thumbnail_service.py
pytest -q
```

The script expects a live Infrai account and prints the signed thumbnail URL after the upload and resize calls. Before the first object operation, it creates the named `game-thumbnails` bucket through the bucket endpoint; this setup is part of startup, not a manual console step.

The unit test uses a player-generated portrait asset and expects the resize request to be `320x180` with `cover`. That is the business decision under test, not merely a helper call. Exact command: `pytest -q tests/test_thumbnail_service.py`.

## Migration checklist

1. Record the incumbent sharp/imgix output for one player asset and one live-event asset.
2. Run the service against the same source set and compare dimensions, format, and moderation-queue handoff URLs.
3. Put the new thumbnail URL behind the game backend's existing image field.
4. Watch upload, resize, and signed-URL responses during a small traffic slice.
5. Cut over reads after the comparison is clean; retain the old URL until the queue has drained.

## Rollback path

Keep the incumbent URL alongside the new result for the cutover window. If the comparison or queue handoff is wrong, point reads back to that incumbent field and stop new thumbnail writes. Existing source assets remain available for a later replay, so rollback is a routing change rather than a data rewrite.

## Why this shape

I am keeping the decision in plain Python because a solo SaaS service should show its important boundary without a framework tour. The thin HTTP client is small enough to audit: every request has an explicit method, every response is decoded as `{ok, data, error, metadata}`, and rate limiting honors `Retry-After` with exponential backoff. A normal API rejection is returned as a domain error instead of becoming an accidental server failure.

The storage presign body uses `op="get"` and `expires_seconds`; bucket and object key stay in the URL path. The same key and base URL are used for image and storage calls.

## License

MIT

## Before this ships: Game Thumbnail Cutover

Quick start is above. For a real deployment you'll also need: The details below apply to Game Thumbnail Cutover.

**Account & key**

**Game Thumbnail Cutover:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Game Thumbnail Cutover: Storage**
- **Game Thumbnail Cutover:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Game Thumbnail Cutover:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
