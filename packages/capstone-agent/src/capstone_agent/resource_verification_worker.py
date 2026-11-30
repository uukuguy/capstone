"""Bounded verification of admitted uploads outside the Thread scheduler."""

import logging
import secrets
from time import monotonic

from .resource_projection import claim_verification, renew_verification
from .thread_resources import ResourceUploads


def verify_next(uploads, stop, *, lease_seconds=60):
    if stop.is_set():
        return False
    with uploads.service._connect() as connection:
        claim = claim_verification(connection, secrets.token_hex(16), lease_seconds)
    if claim is None:
        return False
    renew_at = monotonic() + lease_seconds / 3

    def check():
        nonlocal renew_at
        if stop.is_set():
            raise InterruptedError('resource verification worker stopping')
        if monotonic() >= renew_at:
            with uploads.service._connect() as connection:
                if not renew_verification(connection, claim, lease_seconds):
                    raise InterruptedError('resource verification lease lost')
            renew_at = monotonic() + lease_seconds / 3

    check()
    uploads.verify_claim(claim, check=check)
    return True


def serve_resource_verifications(service, objects, stop):
    uploads = ResourceUploads(service, objects)
    logger = logging.getLogger(__name__)
    while not stop.is_set():
        try:
            if verify_next(uploads, stop):
                continue
        except Exception as error:
            if not stop.is_set():
                logger.warning('Resource verification interrupted; exception_type=%s', type(error).__name__)
        stop.wait(1)
