#!/usr/bin/env python3

# A queued CONNECT must not request writes while TLS is waiting for the server.

from mosq_test_helper import *
import ssl
import subprocess

mosq_test.require_features(["WITH_TLS"])
port = mosq_test.get_port()
listener = mosq_test.listen_sock(port)
client = subprocess.Popen(
    [Path(mosq_test.get_build_root(), "test", "lib", "c", mosq_test.get_build_type(),
          "08-ssl-want-write.exe"), str(port)],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
)
conn = None
try:
    conn, _ = listener.accept()
    conn.settimeout(10)
    # Withhold ServerHello until the client has checked its write interest.
    assert client.stdout.readline() == b"waiting for TLS server\n"
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=f"{ssl_dir}/all-ca.crt")
    context.load_cert_chain(f"{ssl_dir}/server.crt", f"{ssl_dir}/server.key")
    conn = context.wrap_socket(conn, server_side=True)
    mosq_test.do_receive_send(conn, mqtt_packets.gen_connect("08-ssl-want-write"),
                             mqtt_packets.gen_connack(rc=0), "connect")
    mosq_test.expect_packet(conn, "publish", mqtt_packets.gen_publish("write-interest", 0, "test"))
    assert client.wait(timeout=10) == 0, client.returncode
finally:
    if conn is not None:
        conn.close()
    listener.close()
    if client.poll() is None:
        client.kill()
    stdout, stderr = client.communicate(timeout=10)
    if stderr:
        print(stderr.decode())
