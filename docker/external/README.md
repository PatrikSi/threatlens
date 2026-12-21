# External runtime references

The official Redis Bookworm image and both platform manifests are pinned in
[`config/runtime-images.json`](../../config/runtime-images.json). Its upstream
build source is
[redis/docker-library-redis at the reviewed commit](https://github.com/redis/docker-library-redis/tree/346d38e447b5f2266de15081b60f952448c93594/debian).
The vendor owns the server image and its notices; ThreatLens configures it in
Compose and records its actual immutable scan/runtime identity.

`redis-alpine/` retains the exact earlier official Alpine recipe, entrypoint and
Docker-library license used by the migration/rollback fixture. These historical
reference files are outside the PostgreSQL build context and are not a current
ThreatLens image recipe. Their source commit is
`346d38e447b5f2266de15081b60f952448c93594` in the same upstream repository's
`alpine` directory.
