# =============================================================================
# FILE: app/cli_commands/evidence_cli.py
# DESCRIPTION: CLI audit, orphan, and SHA-256 integrity commands for Cortex.
# =============================================================================

from __future__ import annotations

from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
)

import click

from flask.cli import with_appcontext


@click.command("evidence-audit")
@with_appcontext
def evidence_audit() -> None:
    """Summarize EvidencePlane artifacts, claims, and sealed bundles."""
    artifacts = EvidenceArtifact.query.count()
    claims = EvidenceClaim.query.count()
    bundles = EvidenceBundle.query.all()
    sealed = [b for b in bundles if b.status == "SEALED"]
    drafts = [b for b in bundles if b.status != "SEALED"]
    valid_seals = sum(1 for b in sealed if b.verify_seal())
    click.echo(
        f"[EVIDENCE_AUDIT] artifacts={artifacts} claims={claims} "
        f"bundles={len(bundles)} sealed={len(sealed)} "
        f"drafts={len(drafts)} valid_seals={valid_seals}"
    )


@click.command("evidence-orphans")
@with_appcontext
def evidence_orphans() -> None:
    """Detect unreferenced EvidenceArtifacts and empty EvidenceBundles."""
    orphan_artifacts = EvidenceArtifact.query.filter(
        ~EvidenceArtifact.claims.any()
    ).all()
    empty_bundles = EvidenceBundle.query.filter(
        ~EvidenceBundle.claims.any()
    ).all()
    click.echo(
        f"[EVIDENCE_ORPHANS] unreferenced_artifacts={len(orphan_artifacts)} "
        f"empty_bundles={len(empty_bundles)}"
    )
    for art in orphan_artifacts:
        click.echo(f"  orphan_artifact id={art.id} uri={art.source_uri}")
    for bnd in empty_bundles:
        click.echo(f"  empty_bundle id={bnd.id} trace_id={bnd.trace_id}")


@click.command("evidence-integrity")
@with_appcontext
def evidence_integrity() -> None:
    """Verify SHA-256 digests across all artifacts and sealed bundles."""
    bad_artifacts = [
        a.id for a in EvidenceArtifact.query.all() if not a.verify_integrity()
    ]
    bad_bundles = [
        b.id
        for b in EvidenceBundle.query.filter_by(status="SEALED").all()
        if not b.verify_seal()
    ]
    if bad_artifacts or bad_bundles:
        raise click.ClickException(
            f"Integrity check failed: bad_artifacts={bad_artifacts} "
            f"bad_bundles={bad_bundles}"
        )
    click.echo(
        "[EVIDENCE_INTEGRITY] OK: all artifacts and sealed bundles verified."
    )
