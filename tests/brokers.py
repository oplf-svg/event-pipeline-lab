"""Three brokers of Kafka in containers on this machine, for tests that kill them, let them forget and empty them. Nothing
listens outside of it."""

import base64
import os
import pathlib
import secrets
import subprocess
import time

IMAGE = "apache/kafka:4.3.2@sha256:852a0d49fc4e656b022e7f23785411802c9a088c78a7c5e39f33969de9c227a7"
# Not between 32768 and 60999: Linux gives those to whoever asks something, and would not have them when a broker begins again.
PORTS = {1: 29092, 2: 29093, 3: 29094}
LABEL = "event-pipeline-lab"
LOGS = pathlib.Path(__file__).resolve().parents[1] / "build" / "kafka"


def docker(*words, check=True):
    done = subprocess.run(["docker", *words], capture_output=True, text=True)
    if done.returncode and check:
        raise RuntimeError(f"docker {words[0]}: {done.stderr.strip()[-500:]}")
    return done.stdout.strip()


class Brokers:
    """Each is a broker and a controller at once, which is fine for a test and not for a company."""

    def __init__(self):
        self.name, self.client = f"{LABEL}-{secrets.token_hex(4)}", None
        self.settings = {"bootstrap.servers": ",".join(f"localhost:{port}" for port in PORTS.values()), "broker.address.family": "v4"}

    def start(self):
        docker("network", "create", "--label", LABEL, self.name)
        self.fill()

    def fill(self):
        """Three new ones that have never stored anything."""
        self.client = None
        # Not entirely by chance: a name that begins with a dash would be taken for an option.
        cluster = base64.urlsafe_b64encode(b"lab" + os.urandom(13)).decode().rstrip("=")
        for number, port in PORTS.items():
            settings = {
                "CLUSTER_ID": cluster, "KAFKA_NODE_ID": number, "KAFKA_PROCESS_ROLES": "broker,controller",
                "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": "CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT,PLAINTEXT_HOST:PLAINTEXT",
                "KAFKA_CONTROLLER_QUORUM_VOTERS": "1@kafka-1:9093,2@kafka-2:9093,3@kafka-3:9093", "KAFKA_CONTROLLER_LISTENER_NAMES": "CONTROLLER",
                "KAFKA_LISTENERS": "PLAINTEXT://:19092,CONTROLLER://:9093,PLAINTEXT_HOST://:9092", "KAFKA_INTER_BROKER_LISTENER_NAME": "PLAINTEXT",
                "KAFKA_ADVERTISED_LISTENERS": f"PLAINTEXT://kafka-{number}:19092,PLAINTEXT_HOST://localhost:{port}", "KAFKA_LOG_DIRS": "/tmp/kraft-combined-logs",
                # A line is accepted when all copies that are in step have it, and two at least have to be. Whoever has missed something
                # is never asked first.
                "KAFKA_DEFAULT_REPLICATION_FACTOR": 3, "KAFKA_MIN_INSYNC_REPLICAS": 2, "KAFKA_UNCLEAN_LEADER_ELECTION_ENABLE": "false",
                # A topic that is written wrongly is not made by itself.
                "KAFKA_AUTO_CREATE_TOPICS_ENABLE": "false",
                # Nobody moves a part by itself in the middle of a test. What is too much is looked for each second, and not every five minutes.
                "KAFKA_AUTO_LEADER_REBALANCE_ENABLE": "false",
                "KAFKA_LOG_RETENTION_CHECK_INTERVAL_MS": 1000,
                "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": 3, "KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS": 0,
                "KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR": 3, "KAFKA_TRANSACTION_STATE_LOG_MIN_ISR": 2,
                "KAFKA_SHARE_COORDINATOR_STATE_TOPIC_REPLICATION_FACTOR": 3, "KAFKA_SHARE_COORDINATOR_STATE_TOPIC_MIN_ISR": 2,
                "KAFKA_HEAP_OPTS": "-Xms256m -Xmx512m",
            }
            docker(
                "run", "--detach", "--label", LABEL, "--name", f"{self.name}-{number}", "--hostname", f"kafka-{number}", "--network", self.name, "--network-alias", f"kafka-{number}",
                "--publish", f"127.0.0.1:{port}:9092", "--memory", "1500m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                *(word for name, value in settings.items() for word in ("--env", f"{name}={value}")), IMAGE,
            )
        self.wait()

    def kill(self, number):
        docker("kill", "--signal", "KILL", f"{self.name}-{number}")

    def again(self, number):
        docker("start", f"{self.name}-{number}")

    def running(self):
        """The numbers of those that run, as Docker says it."""
        return {number for number in PORTS if docker("inspect", "--format", "{{.State.Running}}", f"{self.name}-{number}") == "true"}

    def heal(self):
        """Whoever does not run begins again. What one test has left behind is in no other one's way."""
        for number in PORTS.keys() - self.running():
            self.again(number)
        self.wait()

    def empty(self):
        """All of them begin again, without what they have stored."""
        docker("rm", "--force", "--volumes", *(f"{self.name}-{number}" for number in PORTS))
        self.fill()

    def stop(self):
        """Keeps the end of what they have said, for whoever wants to know why."""
        LOGS.mkdir(parents=True, exist_ok=True)
        for number in PORTS:
            with open(LOGS / f"broker-{number}.txt", "w", encoding="utf-8") as file:
                subprocess.run(["docker", "logs", "--tail", "200", f"{self.name}-{number}"], stdout=file, stderr=subprocess.STDOUT)
        docker("rm", "--force", "--volumes", *(f"{self.name}-{number}" for number in PORTS), check=False)
        docker("network", "rm", self.name, check=False)

    def admin(self):
        """Is kept, because what it was asked ends with it."""
        if self.client is None:
            self.client = self._admin(self.settings["bootstrap.servers"])
        return self.client

    def _admin(self, servers):
        from confluent_kafka.admin import AdminClient

        return AdminClient(self.settings | {"bootstrap.servers": servers, "error_cb": lambda error: None})

    def leaders(self, topic):
        """Of each part, the one that is asked first."""
        return {part: one.leader for part, one in self.admin().list_topics(topic, timeout=30).topics[topic].partitions.items()}

    def records(self, topic, part):
        """The first place of a part that is there, and the one behind the last."""
        from confluent_kafka import Consumer, TopicPartition

        reader = Consumer(self.settings | {"group.id": "counts", "error_cb": lambda error: None})
        try:
            places = reader.get_watermark_offsets(TopicPartition(topic, part), timeout=30)
        finally:
            reader.close()
        if places is None:
            raise RuntimeError("nobody says where a part begins and ends")
        return places

    def wait(self, seconds=180):
        """Until each of them answers for itself, and knows all three. One alone would go on naming those that are gone."""
        from confluent_kafka import KafkaException

        end, left = time.monotonic() + seconds, sorted(PORTS.values())
        while left:
            try:
                if len(self._admin(f"localhost:{left[0]}").list_topics(timeout=5).brokers) == len(PORTS):
                    left.pop(0)
                    continue
            except KafkaException:
                pass
            if time.monotonic() > end:
                raise RuntimeError(f"the brokers at {left} do not come up")
            time.sleep(1)
