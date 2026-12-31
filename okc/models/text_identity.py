"""Stable plain-text provenance within a tenant and silo."""
import hashlib
import os


def file_owner(path: str) -> str:
    # Lexical identity, not file contents or symlink target. The importer
    # has no authority to conflate two different paths (including uploads).
    location = os.path.normcase(os.path.abspath(path))
    return "file:" + hashlib.sha256(os.fsencode(location)).hexdigest()


def text_object_id(owner: str) -> str:
    return "text_" + hashlib.sha256(owner.encode("utf-8")).hexdigest()
