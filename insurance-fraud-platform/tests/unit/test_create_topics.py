from concurrent.futures import Future
from unittest.mock import Mock

import pytest
from confluent_kafka import KafkaError, KafkaException

from producer.create_topics import create_topics


def completed_future():
    future = Future()
    future.set_result(None)
    return future


def failed_future(error_code):
    future = Future()
    future.set_exception(KafkaException(KafkaError(error_code)))
    return future


def test_create_topics_returns_created_topics():
    admin_client = Mock()
    admin_client.create_topics.return_value = {
        "a": completed_future(),
        "b": completed_future()
    }

    assert create_topics(admin_client, ["a", "b"]) == ["a", "b"]


def test_create_topics_ignores_existing_topics():
    admin_client = Mock()
    admin_client.create_topics.return_value = {
        "a": completed_future(),
        "b": failed_future(KafkaError.TOPIC_ALREADY_EXISTS),
    }

    assert create_topics(admin_client, ["a", "b"]) == ["a"]


def test_create_topics_raises_other_errors():
    admin_client = Mock()
    admin_client.create_topics.return_value = {
        "a": failed_future(KafkaError.UNKNOWN_TOPIC_OR_PART),
    }

    with pytest.raises(KafkaException):
        create_topics(admin_client, ["a"])
