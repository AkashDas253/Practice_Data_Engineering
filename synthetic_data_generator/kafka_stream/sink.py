from .config import StreamConfig

MAX_BUFFER_RETRIES = 20


def build_producer_config(config: StreamConfig) -> dict:
    settings = {"message.timeout.ms": 10_000}
    settings.update(config.client_config)
    settings["bootstrap.servers"] = config.bootstrap_servers
    settings["acks"] = config.acks
    return settings


def create_producer(config: StreamConfig):
    from confluent_kafka import Producer

    return Producer(build_producer_config(config))


class Delivery:
    def __init__(self):
        self.delivered = 0
        self.errors: list[str] = []

    def callback(self, error, message) -> None:
        if error is None:
            self.delivered += 1
        else:
            self.errors.append(str(error))

    def problem(self, undelivered: int, flush_timeout: float) -> str | None:
        parts = []
        if self.errors:
            parts.append(f"{len(self.errors)} messages failed to deliver, first error: {self.errors[0]}")
        if undelivered:
            parts.append(f"{undelivered} messages were not acknowledged within {flush_timeout}s")
        return "; ".join(parts) or None


def send(producer, topic: str, key: str | None, value: str, on_delivery) -> None:
    for _ in range(MAX_BUFFER_RETRIES):
        try:
            producer.produce(topic, value=value, key=key, on_delivery=on_delivery)
            producer.poll(0)
            return
        except BufferError:
            producer.poll(0.5)
    raise BufferError("the producer queue stayed full, the broker is not accepting messages")
