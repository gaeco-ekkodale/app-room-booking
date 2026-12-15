# Configuration

## Package variables

In `_docker/.env.schema.yaml`; locally `_docker/.env` from `.env.example`. `DOMAIN`,
`IMAGE_BASE_PATH`, Keycloak, Kafka and S3 are shared variables of the environment. The package fixes the
API host `roombooking.api.${DOMAIN}`, database and user `roombooking`, the client id `app-room-booking`
and `ENVIRONMENT=Production`.

| Variable | What |
|---|---|
| `DOMAIN` | Domain of the environment |
| `KEYCLOAK_SERVER_HOSTNAME` | Keycloak as the browser reaches it, without scheme |
| `KEYCLOAK_REALM` | Realm |
| `KEYCLOAK_CLIENT_SECRET` | Secret of `app-room-booking`, generated on install |
| `KAFKA_ADDRESS` | Kafka bootstrap address |
| `KEYCLOAK_URL` | Keycloak inside the Docker network, without `/realms`; the Kafka token endpoint is built from it |
| `S3_ADDRESS`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | The platform's object store holding the IFC files (read access) |
| `BOOKING_MOUNT_ROUTE`, `NAVIGATION_MOUNT_ROUTE` | Routes of the two menu entries, default `/room-booking`, `/room-navigation` |
| `DB_PASSWORD` | Database password, generated on install |
| `IMAGE_BASE_PATH`, `ROOMBOOKING_SERVER_TAG`, `ROOMBOOKING_CLIENT_TAG` | Registry and image tags |
| `STACK_NAME`, `ENVIRONMENT_NETWORK`, `TRAEFIK_NETWORK`, `VOLUME_BASE_PATH` | Local only; set by the AppOrchestrator when deployed |

## Service settings

In `Server/app/config.py`, from the environment or `Server/.env`:

| Setting | Default | What |
|---|---|---|
| `ENVIRONMENT` | `production` | `development` switches token validation off and treats every request as a local admin; never in a stack |
| `DATABASE_URL` or `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | `localhost:5432`, `roombooking` | PostgreSQL |
| `KEYCLOAK_SERVER_URL`, `KEYCLOAK_REALM`, `KEYCLOAK_AUTHORITY` | `http://localhost:9345`, `gaeco` | Where the JWKS is fetched and the issuer the tokens carry |
| `KEYCLOAK_CLIENT_ID`, `KEYCLOAK_CLIENT_SECRET` | | The app's client: audience of user tokens, Kafka login |
| `KAFKA_ADDRESS`, `KAFKA_TOKEN_ENDPOINT`, `KAFKA_SECURITY_PROTOCOL` | off, `SASL_PLAINTEXT` | Empty address: no readers, no publisher |
| `S3_ADDRESS`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | `http://localhost:8333` | IFC files |
| `CLASS_IBPDI_BUILDING`, `CLASS_IBPDI_ADDRESS`, `CLASS_IFC_*` | IBPDI 2.0, IFC 4.3 | Classes of building, address and the IFC tree |
| `RELATION_AGGREGATES`, `RELATION_CONTAINS`, `RELATIONS_BUILDING_LINK`, `RELATION_ADDRESS` | the gaeco ontologies | Relations of the tree |
| `PROPS_*`, `ADDRESS_*` | IFC 4.3, IBPDI | Property identifiers; address properties match on the last segment |
| `DESK_PATTERN` | `^(schreib)?tisch\b\|^desk\b\|^arbeitsplatz\b\|^workstation\b` | Which furniture is a desk by default |

Topic names, consumer groups and Kafka settings are fixed in the code.

## Client

In `Client/.env.example`: `VITE_API_URL`, `VITE_BOOKING_PATH`, `VITE_NAVIGATION_PATH` are
replaced in the built image at container start. `VITE_KEYCLOAK_AUTHORITY` and
`VITE_KEYCLOAK_CLIENT_ID` are for `npm run dev` only (`StandaloneApp.tsx`); with an empty authority the
client runs without login against a server started with `ENVIRONMENT=development`.

## Labels

In `_docker/docker-compose.yml`. The server carries `app.client=app-room-booking`, `app.client.secret`,
`app.client.kafka=true` and `app.client.role.admin` (the admin role, see
[Setting up RoomBooking](../user/07-setup.md#desks-and-admins)). The three client containers carry
`app.client=app-room-booking` and pick their module with `app.mfe.exposedModule`: `BookingApp`
(Raumbuchung) and `NavigationApp` (Navigation) with a menu entry, `SpaceBookingViewer` (Buchung) with
`app.mfe.viewer.classifications`.
