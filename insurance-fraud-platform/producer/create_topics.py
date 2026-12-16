from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

KAFKA_BOOTSTRAP_SERVERS = "localhost:9092"

TOPICS = [
    "insurance.claims",
    "insurance.claims.validated",
    "insurance.claims.dlq",
]


def create_topics(admin_client, topics=TOPICS):
    """Create the topics, ignoring any that already exists.
    
    Returns the list of topics that were newly created.
    """
    new_topics = [
        NewTopic(topic, num_partitions=1, replication_factor=1)
        for topic in topics
    ]

    created = []

    for topic, future in admin_client.create_topics(new_topics).items():
        try:
            future.result()
            created.append(topic)
        except KafkaException as error:
            if error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise

    return created


def main():
    admin_client = AdminClient({"bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS})

    created = create_topics(admin_client)

    for topic in TOPICS:
        status = "created" if topic in created else "already exists"
        print(f"{topic}: {status}")

if __name__ == "__main__":
    main()