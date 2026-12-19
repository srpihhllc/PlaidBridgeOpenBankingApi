# /home/srpihhllc/PlaidBridgeOpenBankingApi/app/cli/__init__.py
"""
Cockpit CLI Command Registry

This module registers all cockpit-grade CLI commands for operator access.
"""

from app.cli_commands.basic_commands import init_db, verify_sandbox
from app.cli_commands.blueprint_emit import blueprint_emit
from app.cli_commands.cli_template_audit import template_audit
from app.cli_commands.cli_template_block_audit import (
    template_block_audit_command,
)
from app.cli_commands.cli_template_inheritance import (
    template_inheritance_command,
)
from app.cli_commands.diagnostics_cli import diagnostics_full
from app.cli_commands.emit_blueprint_inspector import emit_blueprint_inspector
from app.cli_commands.evidence_cli import (
    evidence_audit,
    evidence_integrity,
    evidence_orphans,
)
from app.cli_commands.route_map_dump import route_map_command as route_map_dump
from app.cli_commands.sweep_endpoints import sweep_endpoints
from app.cli_commands.validate_relationships import (
    validate_relationships_command,
)
from app.scripts.cli_template_tracer import trace_templates_command

from flask import Flask

from .cockpit_pdf_test import test_cockpit_pdf
from .doctor import doctor
from .grant_pulse import grant_pulse
from .reset_and_reseed import reset_and_reseed
from .seed_admin import seed_admin
from .seed_all import seed_all
from .seed_everything import seed_everything
from .seed_fraud_cases import seed_fraud_cases
from .seed_lender import seed_lender
from .seed_mock_bank_transfers_all import seed_mock_bank_transfers_all
from .seed_mock_bank_transfers_audit import seed_mock_bank_transfers_audit
from .seed_mock_bank_transfers_flags import seed_mock_bank_transfers_flags
from .seed_mock_bank_transfers_summary import (
    seed_mock_bank_transfers_summary,
)
from .seed_mock_transactions import seed_mock_transactions
from .seed_subscriber import seed_subscriber
from .seed_timeline import seed_timeline
from .seed_todos import seed_todos
from .statement_leaders import statement_leaders
from .statement_pulse import statement_pulse


def init_app(flask_app: Flask) -> None:
    """Attach all cockpit commands directly to Flask CLI."""
    for cmd in cli_command_lattice.values():
        flask_app.cli.add_command(cmd)


cli_command_lattice = {
    "verify_sandbox": verify_sandbox,
    "init_db": init_db,
    "route_map_dump": route_map_dump,
    "validate_relationships": validate_relationships_command,
    "template_inheritance": template_inheritance_command,
    "template_block_audit": template_block_audit_command,
    "sweep_endpoints": sweep_endpoints,
    "grant_pulse": grant_pulse,
    "statement_pulse": statement_pulse,
    "statement_leaders": statement_leaders,
    "emit_blueprint_inspector": emit_blueprint_inspector,
    "blueprint_emit": blueprint_emit,
    "test_cockpit_pdf": test_cockpit_pdf,
    "diagnostics_full": diagnostics_full,
    "evidence_audit": evidence_audit,
    "evidence_orphans": evidence_orphans,
    "evidence_integrity": evidence_integrity,
    "trace_templates": trace_templates_command,
    "template_audit": template_audit,
    "seed_admin": seed_admin,
    "seed_subscriber": seed_subscriber,
    "seed_lender": seed_lender,
    "seed_all": seed_all,
    "reset_and_reseed": reset_and_reseed,
    "doctor": doctor,
    "seed_mock_transactions": seed_mock_transactions,
    "seed_fraud_cases": seed_fraud_cases,
    "seed_timeline": seed_timeline,
    "seed_todos": seed_todos,
    "seed_everything": seed_everything,
    "seed_mock_bank_transfers_flags": seed_mock_bank_transfers_flags,
    "seed_mock_bank_transfers_all": seed_mock_bank_transfers_all,
    "seed_mock_bank_transfers_summary": seed_mock_bank_transfers_summary,
    "seed_mock_bank_transfers_audit": seed_mock_bank_transfers_audit,
}


register_cli_commands = init_app


__all__ = [
    "init_app",
    "register_cli_commands",
    "cli_command_lattice",
]
