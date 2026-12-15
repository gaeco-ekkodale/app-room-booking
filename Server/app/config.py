# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Service settings, read from the environment (names as in the other gaeco Python services)."""

from functools import cached_property

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

IFC = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # "development" switches off token validation and signs every request in as a local admin.
    # Opt-in only: an image started without ENVIRONMENT must not accept requests without a token.
    environment: str = "production"
    log_level: str = "info"

    # PostgreSQL. DATABASE_URL, when set, wins over the single DB_* values (tests, local runs).
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "roombooking"
    db_user: str = "roombooking"
    db_password: str = "roombooking"
    database_url: str | None = None

    # Keycloak. The server URL is where the JWKS is fetched (the internal address in a stack);
    # the authority is the issuer the tokens carry (the public address). They differ behind
    # Traefik, so both are configurable, as in the IFC Importer.
    keycloak_server_url: str = "http://localhost:9345"
    keycloak_realm: str = "gaeco"
    keycloak_authority: str | None = None

    # --- Identity and Kafka ------------------------------------------------------------------
    # The client app-<name>; the AppOrchestrator sets both. Every token the API accepts names it
    # in "aud", its client roles are in resource_access.<client id>.roles ("admin" administers).
    keycloak_client_id: str = ""
    keycloak_client_secret: str = ""
    # Broker address; empty switches the readers and the event publisher off (unit tests, a
    # service without a platform). With a broker, the client id, the secret and the token
    # endpoint are required: the broker accepts only SASL/OAUTHBEARER with a token of the client.
    kafka_address: str = ""
    kafka_token_endpoint: str = ""
    # SASL_SSL where the operator's listener uses TLS.
    kafka_security_protocol: str = "SASL_PLAINTEXT"

    # Classifications, matched in full (case-insensitive). Space and furniture also match their
    # predefined-type subclasses (IfcSpaceINTERNAL, IfcFurnitureDESK, ...), as the ontology allows.
    class_ibpdi_building: str = "https://ibpdi.org/ontology/2.0/Building"
    class_ibpdi_address: str = "https://ibpdi.org/ontology/2.0/Address"
    class_ifc_project: str = f"{IFC}/class/IfcProject"
    class_ifc_site: str = f"{IFC}/class/IfcSite"
    class_ifc_building: str = f"{IFC}/class/IfcBuilding"
    class_ifc_storey: str = f"{IFC}/class/IfcBuildingStorey"
    class_ifc_space: str = f"{IFC}/class/IfcSpace"
    class_ifc_furniture: str = f"{IFC}/class/IfcFurniture"

    # Relations, always parent (subject) -> child (object).
    relation_aggregates: str = "https://gaeco.ekkodale.com/ontology/aggregates"
    relation_contains: str = "https://gaeco.ekkodale.com/ontology/containsElement"
    # IBPDI building -> its IFC trees: the IfcBuilding of an uploaded model or one made by hand.
    # Comma separated.
    relations_building_link: str = "http://gaeco.example.org/links#BuildingHasIfcBuilding"

    # IBPDI address -> building: where the building is, when its IFC model does not say.
    relation_address: str = "https://ibpdi.org/ontology/2.0/addressHasBuilding"

    # Properties, matched in full. Comma separated lists: the first filled one wins.
    props_name: str = (
        f"{IFC}/prop/Name,https://ibpdi.org/ontology/2.0/Building/Name,"
        "https://ibpdi.org/ontology/2.0/Name"
    )
    props_long_name: str = f"{IFC}/prop/LongName"
    props_global_id: str = f"{IFC}/prop/GlobalId"
    props_object_type: str = f"{IFC}/prop/ObjectType"
    props_area: str = f"{IFC}/prop/NetFloorArea"
    # Address properties are matched on the last segment of their identifier, like the Map
    # Viewer does (the IBPDI guideline names them .../Address/DeprecatedLatitude and alike).
    address_latitude: str = "DeprecatedLatitude,Latitude"
    address_longitude: str = "DeprecatedLongitude,Longitude"
    address_street: str = "StreetName"
    address_house_number: str = "HouseNumber"
    address_postal_code: str = "PostalCode"
    address_city: str = "City"

    # --- IFC models (geometry for the navigation) ---------------------------------------------
    # The IFC Importer's files are in the platform's object store (SeaweedFS).
    s3_address: str = "http://localhost:8333"
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # Which furniture is a bookable desk: matched (case-insensitive) against ObjectType and Name.
    # "Tisch 1200x800" and "Schreibtisch" are desks; "Tischkicker" and "Bistrotisch" are not.
    desk_pattern: str = r"^(schreib)?tisch\b|^desk\b|^arbeitsplatz\b|^workstation\b"

    @staticmethod
    def _list(value: str) -> tuple[str, ...]:
        return tuple(v.strip() for v in value.split(",") if v.strip())

    @cached_property
    def building_link_relations(self) -> frozenset[str]:
        return frozenset(r.lower() for r in self._list(self.relations_building_link))

    @property
    def graph_enabled(self) -> bool:
        return bool(self.kafka_address.strip())

    @property
    def is_development(self) -> bool:
        return self.environment.strip().lower() == "development"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        # Built, not formatted: a password with "@", "/" or "%" has to be escaped.
        return URL.create(
            "postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        ).render_as_string(hide_password=False)

    @property
    def issuer(self) -> str:
        return self.keycloak_authority or (
            f"{self.keycloak_server_url.rstrip('/')}/realms/{self.keycloak_realm}"
        )

    @property
    def jwks_url(self) -> str:
        return (
            f"{self.keycloak_server_url.rstrip('/')}/realms/{self.keycloak_realm}"
            "/protocol/openid-connect/certs"
        )


settings = Settings()
