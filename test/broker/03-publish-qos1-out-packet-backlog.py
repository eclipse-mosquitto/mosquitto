#!/usr/bin/env python3

# Are QoS 1 messages still delivered when they are written while the client's
# outgoing packet backlog is full (max_queued_messages)? A QoS 1 PUBLISH holds
# an inflight slot once it is written, so it must not be dropped: it would never
# be acknowledged and its slot would never be returned. Also checks that each
# drop episode is logged.

from mosq_test_helper import *

QOS0_COUNT = 200
QOS0_PAYLOAD = "x" * 65536
QOS1_COUNT = 4

def write_config(filename, port):
    with open(filename, 'w') as f:
        f.write("listener %d\n" % (port))
        f.write("allow_anonymous true\n")
        f.write("max_inflight_messages 2\n")
        f.write("max_queued_messages 5\n")

def recv_exact(sock, length):
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise mosq_test.TestError("connection closed")
        data += chunk
    return data

def read_packet(sock):
    cmd, = struct.unpack("!B", recv_exact(sock, 1))
    rl = 0
    multiplier = 1
    while True:
        byte, = struct.unpack("!B", recv_exact(sock, 1))
        rl += (byte & 127) * multiplier
        multiplier *= 128
        if byte & 128 == 0:
            break
    return (cmd, recv_exact(sock, rl))

def parse_publish(body, qos, proto_ver):
    tlen, = struct.unpack("!H", body[0:2])
    pos = 2 + tlen
    mid = None
    if qos > 0:
        mid, = struct.unpack("!H", body[pos:pos+2])
        pos += 2
    if proto_ver == 5:
        proplen = 0
        multiplier = 1
        while True:
            byte = body[pos]
            pos += 1
            proplen += (byte & 127) * multiplier
            multiplier *= 128
            if byte & 128 == 0:
                break
        pos += proplen
    return (mid, body[pos:])

def connect(client_id, port, proto_ver, small_rcvbuf=False):
    if proto_ver == 5:
        props = mqtt5_props.gen_uint16_prop(mqtt5_props.RECEIVE_MAXIMUM, 2)
    else:
        props = b""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if small_rcvbuf:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.settimeout(20)
    sock.connect(("localhost", port))
    sock.send(mqtt_packets.gen_connect(client_id, keepalive=60, proto_ver=proto_ver, properties=props))
    (cmd, body) = read_packet(sock)
    if cmd != 0x20 or body[1] != 0:
        raise mosq_test.TestError("%s connack" % (client_id))
    return sock

def do_round(sub_sock, pub_sock, proto_ver, round_no):
    qos0_publish = mqtt_packets.gen_publish("backlog/qos0", qos=0, payload=QOS0_PAYLOAD, proto_ver=proto_ver)
    for i in range(QOS0_COUNT):
        pub_sock.sendall(qos0_publish)
    mosq_test.do_ping(pub_sock)

    expected = set()
    for i in range(QOS1_COUNT):
        payload = "round%d-%d" % (round_no, i)
        expected.add(payload.encode('utf-8'))
        publish = mqtt_packets.gen_publish("backlog/qos1", qos=1, mid=100+i, payload=payload, proto_ver=proto_ver)
        pub_sock.sendall(publish)
        (cmd, body) = read_packet(pub_sock)
        if cmd != 0x40:
            raise mosq_test.TestError("pub puback")

    qos0_received = 0
    while expected:
        (cmd, body) = read_packet(sub_sock)
        if cmd & 0xF0 != 0x30:
            raise mosq_test.TestError("unexpected packet 0x%02x" % (cmd))
        qos = (cmd & 0x06) >> 1
        (mid, payload) = parse_publish(body, qos, proto_ver)
        if qos == 0:
            qos0_received += 1
        else:
            expected.discard(payload)
            sub_sock.send(mqtt_packets.gen_puback(mid, proto_ver=proto_ver))

    if qos0_received >= QOS0_COUNT:
        raise mosq_test.TestError("outgoing backlog never filled up, nothing tested")

def do_test(proto_ver):
    rc = 1

    port = mosq_test.get_port()
    conf_file = os.path.basename(__file__).replace('.py', '.conf')
    write_config(conf_file, port)
    broker = mosq_test.start_broker(filename=os.path.basename(__file__), port=port, use_conf=True)

    try:
        sub_sock = connect("backlog-sub", port, proto_ver, small_rcvbuf=True)
        sub_sock.send(mqtt_packets.gen_subscribe(1, "backlog/#", 1, proto_ver=proto_ver))
        (cmd, body) = read_packet(sub_sock)
        if cmd != 0x90:
            raise mosq_test.TestError("suback")

        pub_sock = connect("backlog-pub", port, proto_ver)

        do_round(sub_sock, pub_sock, proto_ver, 1)
        do_round(sub_sock, pub_sock, proto_ver, 2)
        mosq_test.do_ping(sub_sock)

        rc = 0
        sub_sock.close()
        pub_sock.close()
    except (mosq_test.TestError, socket.timeout) as err:
        print(err)
    finally:
        os.remove(conf_file)
        mosq_test.terminate_broker(broker)
        if mosq_test.wait_for_subprocess(broker):
            print("broker not terminated")
            if rc == 0: rc=1
        log = mosq_test.broker_log(broker)
        drops_logged = log.count("Outgoing messages are being dropped for client backlog-sub.")
        if rc == 0 and drops_logged != 2:
            print("expected 2 drop episodes logged, got %d" % (drops_logged))
            rc = 1
        if rc:
            print(log[-3000:])
            print("proto_ver=%d" % (proto_ver))
            exit(rc)


do_test(proto_ver=4)
do_test(proto_ver=5)
exit(0)
