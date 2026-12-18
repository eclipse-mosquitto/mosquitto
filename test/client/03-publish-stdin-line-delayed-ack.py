#!/usr/bin/env python3

# Check that mosquitto_pub -l waits for all QoS 1 messages to be acknowledged
# before disconnecting, even when the PUBACKs arrive slowly and more messages
# are queued than can be in flight at once.

from mosq_test_helper import *

def do_test(proto_ver):
    rc = 1

    if proto_ver == 5:
        V = 'mqttv5'
    else:
        V = 'mqttv311'

    port = mosq_test.get_port()

    env = {
        'XDG_CONFIG_HOME':'/tmp/missing'
    }
    env = mosq_test.env_add_ld_library_path(env)
    cmd = [mosq_paths.mosquitto_pub,
            '-p', str(port),
            '-q', '1',
            '-t', '03/pub/stdin/line/delayed',
            '-l',
            '-V', V
            ]

    count = 50
    connect_packet = mqtt_packets.gen_connect("", proto_ver=proto_ver)
    connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
    disconnect_packet = mqtt_packets.gen_disconnect(proto_ver=proto_ver)

    sock = mosq_test.listen_sock(port)
    pub = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        pub.stdin.write(b''.join(b'message%d\n' % i for i in range(1, count+1)))
        pub.stdin.close()

        (conn, address) = sock.accept()
        conn.settimeout(5)

        mosq_test.expect_packet(conn, "connect", connect_packet)
        conn.send(connack_packet)

        for i in range(1, count+1):
            publish_packet = mqtt_packets.gen_publish("03/pub/stdin/line/delayed", qos=1, mid=i, payload="message%d" % i, proto_ver=proto_ver)
            mosq_test.expect_packet(conn, "publish %d" % i, publish_packet)
            # Slow acknowledgements, so that stdin is finished long before
            # the last message has been sent.
            time.sleep(0.02)
            conn.send(mqtt_packets.gen_puback(mid=i, proto_ver=proto_ver))

        mosq_test.expect_packet(conn, "disconnect", disconnect_packet)
        conn.close()

        if mosq_test.wait_for_subprocess(pub):
            print("pub not terminated")
        elif pub.returncode == 0:
            rc = 0
    except mosq_test.TestError:
        pass
    finally:
        sock.close()
        if pub.poll() is None:
            pub.terminate()
            pub.wait()

    if rc:
        raise ValueError(rc)


do_test(proto_ver=4)
do_test(proto_ver=5)
