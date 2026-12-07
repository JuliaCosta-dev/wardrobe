from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)


def test_access_token_contains_user_and_access_type():
    user_id = uuid4()

    payload = decode_access_token(create_access_token(user_id))

    assert payload["sub"] == str(user_id)
    assert payload["type"] == "access"
    assert payload["exp"] > payload["iat"]


def test_access_token_rejects_wrong_token_type():
    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "type": "refresh",
            "exp": datetime.now(UTC) + timedelta(minutes=1),
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )

    with pytest.raises(jwt.InvalidTokenError, match="Invalid token type"):
        decode_access_token(token)


def test_access_token_rejects_expired_signature():
    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "type": "access",
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_access_token_rejects_malformed_value():
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token("not-a-jwt")


def test_refresh_tokens_are_random_and_stored_as_hashes():
    first = create_refresh_token()
    second = create_refresh_token()

    assert first != second
    assert hash_refresh_token(first) != first
    assert hash_refresh_token(first) == hash_refresh_token(first)
    assert len(hash_refresh_token(first)) == 64


def test_password_hash_verifies_only_the_original_password():
    password_hash = hash_password("Correct-Horse-42!")

    assert password_hash != "Correct-Horse-42!"
    assert verify_password("Correct-Horse-42!", password_hash)
    assert not verify_password("Wrong-Password-42!", password_hash)
