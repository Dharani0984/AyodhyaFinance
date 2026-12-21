"""Shared database configuration and session/table access."""
from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import MetaData, Table, create_engine

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

IDENTITY_TABLES = {
    name: f"identity_{name}"
    for name in (
        "users", "roles", "user_branch_roles", "branches", "role_permission",
        "org_bulk_imports", "allocation_teams", "team_members", "stage_team_map",
    )
}

MODULE_TABLES = {
    "audit": ("events", "pending_changes"),
    "masters": (
        "vendors", "vendor_branches", "vendor_cities", "banks", "lenders", "states",
        "cities", "pincodes", "branch_serviceability", "reason_codes", "holidays",
        "weekly_offs", "working_hours", "audit_events", "bulk_imports",
        "workflow_templates",
    ),
    "notification": ("templates", "audit_events", "deliveries"),
    "product_policy": ("products", "charges", "charge_mappings", "policies", "decisions"),
    "documents": ("workflow_configurations", "execution_mappings", "template_versions", "application_template_values", "pack_versions", "pack_items", "stamp_duty_rules",
        "stamp_certificates", "signing_sessions", "signers", "fallback_reviews"),
    "insurance": ("insurers", "plans", "premium_rates", "form_mappings", "elections",
        "submissions", "certificates", "remittances"),
    "integration_adapter": ("api_call_log", "mock_controls", "negative_list"),
}
PREFIXED_TABLES = {
    (module, name): f"{module}_{name}"
    for module, names in MODULE_TABLES.items()
    for name in names
}


@lru_cache
def database(service: str):
    """Return the configured SQLAlchemy engine for a database service."""
    url = os.getenv(f"{service.upper()}_DATABASE_URL")
    if not url and service in {"audit", "masters", "notification", "product_policy"}:
        url = os.environ["LOS_DATABASE_URL"]
    if not url:
        raise RuntimeError(f"{service.upper()}_DATABASE_URL is not configured")
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def table(service: str, name: str):
    """Reflect a table, applying the identity module's physical prefix."""
    physical_name = IDENTITY_TABLES.get(name, name) if service == "identity" else PREFIXED_TABLES.get((service, name), name)
    return Table(physical_name, MetaData(), autoload_with=database(service))
