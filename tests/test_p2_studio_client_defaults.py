"""P2 Studio client default-scope contract.

Locks the TypeScript client hard defaults so they stay aligned with
okc/server/app.py hard defaults (tenant_default / silo_default).

Why source-level:
  Studio has no vitest/jest runner. The backend regression
  test_upload_compile_read_with_hard_defaults exercises the HTTP path but
  does not instantiate localApiStore or apiService. This test closes that
  gap without adding a frontend test framework.

Does not claim:
  - Deployed multi-tenant authorization
  - Runtime env override behavior of Vite (VITE_OKP_TENANT_ID / SILO_ID)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LOCAL_API_STORE = ROOT / "studio" / "src" / "services" / "localApiStore.ts"
API_SERVICE = ROOT / "studio" / "src" / "services" / "apiService.ts"
SERVER_APP = ROOT / "okc" / "server" / "app.py"

EXPECTED_TENANT = "tenant_default"
EXPECTED_SILO = "silo_default"


def _read(path: Path) -> str:
    assert path.is_file(), f"missing: {path}"
    return path.read_text(encoding="utf-8")


def test_local_api_store_hard_defaults_match_server():
    """LocalApiStore TENANT/SILO fallbacks must match server hard defaults."""
    src = _read(LOCAL_API_STORE)

    tenant_match = re.search(
        r"""\|\|\s*[\"']([^\"']+)[\"']\s*;\s*\n\s*const SILO""",
        src,
    )
    silo_match = re.search(
        r"""const SILO\s*=\s*\n?\s*\(\(import\.meta[^;]+?\|\|\s*[\"']([^\"']+)[\"']""",
        src,
        re.DOTALL,
    )
    # More resilient fallbacks if formatting differs
    if not tenant_match:
        tenant_match = re.search(
            r"""VITE_OKP_TENANT_ID[^;]*\|\|\s*[\"']([^\"']+)[\"']""",
            src,
        )
    if not silo_match:
        silo_match = re.search(
            r"""VITE_OKP_SILO_ID[^;]*\|\|\s*[\"']([^\"']+)[\"']""",
            src,
        )

    assert tenant_match, "Could not locate TENANT fallback in localApiStore.ts"
    assert silo_match, "Could not locate SILO fallback in localApiStore.ts"
    assert tenant_match.group(1) == EXPECTED_TENANT, (
        f"localApiStore TENANT fallback is {tenant_match.group(1)!r}, "
        f"expected {EXPECTED_TENANT!r}"
    )
    assert silo_match.group(1) == EXPECTED_SILO, (
        f"localApiStore SILO fallback is {silo_match.group(1)!r}, "
        f"expected {EXPECTED_SILO!r}"
    )


def test_api_service_upload_defaults_match_server():
    """apiService.uploadFile default args must match server hard defaults."""
    src = _read(API_SERVICE)

    match = re.search(
        r'uploadFile\s*\(\s*file\s*:\s*File\s*,\s*'
        r'tenantId\s*:\s*string\s*=\s*["\']([^"\']+)["\']\s*,\s*'
        r'siloId\s*:\s*string\s*=\s*["\']([^"\']+)["\']',
        src,
    )
    if not match:
        # Allow single-line or slightly different spacing
        match = re.search(
            r'uploadFile\([^)]*tenantId\s*:\s*string\s*=\s*["\']([^"\']+)["\']'
            r'[^)]*siloId\s*:\s*string\s*=\s*["\']([^"\']+)["\']',
            src,
            re.DOTALL,
        )

    assert match, "Could not locate uploadFile default parameters in apiService.ts"
    assert match.group(1) == EXPECTED_TENANT, (
        f"uploadFile tenantId default is {match.group(1)!r}, expected {EXPECTED_TENANT!r}"
    )
    assert match.group(2) == EXPECTED_SILO, (
        f"uploadFile siloId default is {match.group(2)!r}, expected {EXPECTED_SILO!r}"
    )


def test_server_hard_defaults_unchanged():
    """Server upload hard defaults remain the alignment target."""
    src = _read(SERVER_APP)
    tenant = re.search(
        r"""tenant_id\s*=\s*request\.form\.get\(\s*[\"']tenant_id[\"']\s*\)\s*"""
        r"""or\s*os\.environ\.get\(\s*[\"']OKP_TENANT_ID[\"']\s*\)\s*"""
        r"""or\s*[\"']([^\"']+)[\"']""",
        src,
    )
    silo = re.search(
        r"""silo_id\s*=\s*request\.form\.get\(\s*[\"']silo_id[\"']\s*\)\s*"""
        r"""or\s*os\.environ\.get\(\s*[\"']OKP_SILO_ID[\"']\s*\)\s*"""
        r"""or\s*[\"']([^\"']+)[\"']""",
        src,
    )
    assert tenant and tenant.group(1) == EXPECTED_TENANT
    assert silo and silo.group(1) == EXPECTED_SILO


def test_client_defaults_are_not_legacy_default_slash_default():
    """Regression guard: reject the pre-fix 'default'/'default' pair."""
    local_src = _read(LOCAL_API_STORE)
    api_src = _read(API_SERVICE)

    for label, src in (("localApiStore", local_src), ("apiService", api_src)):
        bare_tenant = re.search(
            r"""(?:TENANT|tenantId)\s*[^=]*=\s*[^;]*\|\|\s*[\"']default[\"']""",
            src,
        )
        bare_silo = re.search(
            r"""(?:SILO|siloId)\s*[^=]*=\s*[^;]*\|\|\s*[\"']default[\"']""",
            src,
        )
        param_default = re.search(
            r"""(?:tenantId|siloId)\s*:\s*string\s*=\s*[\"']default[\"']""",
            src,
        )
        assert not bare_tenant, f"{label} still falls back to bare tenant 'default'"
        assert not bare_silo, f"{label} still falls back to bare silo 'default'"
        assert not param_default, f"{label} still uses parameter default 'default'"
