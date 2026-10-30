"""Startup checks shared by the installer, CLI and HTTP factory."""


def validate_secret(value):
    if (not isinstance(value, str) or len(value) < 32 or
            value.lower() in {'replace_with_a_random_local_secret', 'change'} or
            len(set(value)) < 8):
        raise RuntimeError(
            'Gallery secret is missing, weak or a placeholder. New instances must use a '
            'persistent random secret; existing databases require their original secret. '
            'Do not replace an existing secret without a credential migration.')
