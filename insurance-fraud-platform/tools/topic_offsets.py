from confluent_kafka import Consumer, TopicPartition

TOPICS = [
    "insurance.claims",
    "insurance.claims.validated",
    "insurance.claims.dlq",
]

consumer = Consumer({
    "bootstrap.servers": "localhost:9092",
    "group.id": "offset-inspector",
})

for topic in TOPICS:
    low, high = consumer.get_watermark_offsets(
        TopicPartition(topic, 0),
        timeout=10,
    )
    print(f"{topic:30} start={low:6} end={high:6} retained={high - low}")

consumer.close()