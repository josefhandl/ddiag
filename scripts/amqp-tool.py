#!venv/bin/python3

import ssl
import sys
import time
from queue import Empty  # raised by SimpleQueue.get() when the timeout expires

from kombu import Connection

# Connection settings - edit before use
host = ""
port = 5672  # 5671 is the usual TLS port
user = ""
password = ""
vhost = ""  # empty string means the default vhost "/"

tls = False
ca_crt = "/home/ubuntu/ca.crt"
client_crt = '/home/ubuntu/tls_client.crt'
client_key = '/home/ubuntu/tls_client.key'

# Queue settings - the queue is declared by every mode except "test"
queue = "test"
durable = True  # has to match the durability of an already existing queue, otherwise the broker refuses the declare

# "produce" settings
messages = 0  # how many messages to generate, 0 = send until interrupted
interval = 1.0  # seconds to sleep between messages, 0 = no delay

# "consume" settings
max_messages = 0  # stop after reading this many messages, 0 = read until interrupted
idle_timeout = 0  # stop after this many seconds without a new message, 0 = wait forever

MODES = ("test", "queue", "produce", "consume")

protocol = "amqps" if tls else "amqp"
url = '{0}://{1}:{2}@{3}:{4}/{5}'.format(protocol, user, password, host, port, vhost)

# Pass the ssl options only when TLS is requested, so a plain amqp:// stays plain
if tls:
    ssl_options = {
        'ca_certs': ca_crt,
        'keyfile': client_key,
        'certfile': client_crt,
        'cert_reqs': ssl.CERT_REQUIRED
    }
else:
    ssl_options = None

def usage():
    print(f"Usage: {sys.argv[0]} <{'|'.join(MODES)}>")
    print(f"Modes:")
    print(f"  test     Only connect to the broker and check the credentials")
    print(f"  queue    Only declare the queue")
    print(f"  produce  Generate test messages and send them to the queue")
    print(f"  consume  Read messages from the queue")
    print(f"All the settings are edited at the top of this file.")
    exit(1)

def limit_reached(count, limit):
    """A limit of 0 means there is no limit and the mode runs until interrupted."""
    if limit == 0:
        return False

    return count >= limit

def do_produce(simple_queue):
    seq = 0

    while not limit_reached(seq, messages):
        seq += 1
        body = f"test {seq}"
        simple_queue.put(body)
        print(f"Sent: {body}")
        if interval:
            time.sleep(interval)

    print(f"Done, {seq} messages sent to queue '{queue}'.")

def do_consume(simple_queue):
    received = 0

    while not limit_reached(received, max_messages):
        try:
            message = simple_queue.get(timeout=idle_timeout or None)
        except Empty:
            print(f"Nothing received for {idle_timeout}s, stopping.")
            break

        routing_key = message.delivery_info.get('routing_key')
        try:
            content = message.payload
        except Exception:
            content = message.body  # message was not published as JSON
        print(f"[{received + 1}] routing key '{routing_key}': {content}")

        message.ack()
        received += 1

    print(f"Done, {received} messages read from queue '{queue}'.")

def run(mode):
    while True:
        try:
            with Connection(url, ssl=ssl_options) as conn:
                conn.connect()
                print(f"Connection established, credentials of user '{user}' are valid.")

                if mode == "test":
                    return

                simple_queue = conn.SimpleQueue(queue, queue_opts={'durable': durable})
                with simple_queue:
                    if mode == "queue":
                        # the queue is declared lazily by SimpleQueue on the first put/get, so do it here
                        simple_queue.queue.declare(channel=conn.default_channel)
                        print(f"Queue '{queue}' declared, durable={durable}.")
                        return
                    elif mode == "produce":
                        do_produce(simple_queue)
                        return
                    elif mode == "consume":
                        do_consume(simple_queue)
                        return
        except KeyboardInterrupt:
            raise
        except Exception as e:
            print(f"Connection error encountered: {e}. Retrying in 5 seconds...")
            time.sleep(5)

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        usage()

    mode = sys.argv[1]

    try:
        run(mode)
    except KeyboardInterrupt:
        # the produce and consume modes run until interrupted
        print("\nInterrupted by user")
    except Exception as e:
        print(f"Mode '{mode}' failed: {e}")
        exit(1)
