#!/usr/bin/env python3

# Check that --pw-file sends the first line of the file as the password,
# without its line ending, and that the last of -P / --pw-file wins.

from mosq_test_helper import *
import tempfile

def do_test(proto_ver, content, args, password_expected):
    port = mosq_test.get_port()

    if proto_ver == 5:
        V = 'mqttv5'
    elif proto_ver == 4:
        V = 'mqttv311'
    else:
        V = 'mqttv31'

    with tempfile.TemporaryDirectory() as tmpdir:
        pwfile = os.path.join(tmpdir, "pwfile")
        with open(pwfile, "wb") as f:
            f.write(content)

        env = {
            'XDG_CONFIG_HOME':'/tmp/missing'
        }
        env = mosq_test.env_add_ld_library_path(env)
        cmd = [mosq_paths.mosquitto_pub,
                '-p', str(port),
                '-i', 'pw-file-test',
                '-u', 'pw-user',
                '-q', '0',
                '-t', '03/pub/pw-file/test',
                '-m', 'message',
                '-V', V
                ] + [pwfile if a == "PWFILE" else a for a in args]

        connect_packet = mqtt_packets.gen_connect("pw-file-test", username="pw-user", password=password_expected, proto_ver=proto_ver)
        connack_packet = mqtt_packets.gen_connack(rc=0, proto_ver=proto_ver)
        publish_packet = mqtt_packets.gen_publish("03/pub/pw-file/test", qos=0, payload="message", proto_ver=proto_ver)

        sock = mosq_test.listen_sock(port)
        pub = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        try:
            (conn, address) = sock.accept()
            conn.settimeout(5)
            mosq_test.expect_packet(conn, "connect", connect_packet)
            conn.send(connack_packet)
            mosq_test.expect_packet(conn, "publish", publish_packet)
            conn.close()
        except Exception:
            print(f"proto_ver={proto_ver} content={content!r} args={args}")
            raise
        finally:
            if mosq_test.wait_for_subprocess(pub):
                print("pub not terminated")
            (stdo, stde) = pub.communicate()
            sock.close()

def do_error_test(content, error):
    with tempfile.TemporaryDirectory() as tmpdir:
        pwfile = os.path.join(tmpdir, "pwfile")
        with open(pwfile, "wb") as f:
            f.write(content)
        client_run(mosq_paths.mosquitto_pub, ['-t', 'topic', '-m', 'message', '--pw-file', pwfile],
                error.replace("PWFILE", pwfile), 1)


if __name__ == '__main__':
    do_error_test(b"", 'Error: Password file "PWFILE" is empty.')
    do_error_test(b"\n", 'Error: Password file "PWFILE" is empty.')
    do_error_test(b"\r\n", 'Error: Password file "PWFILE" is empty.')
    do_error_test(b"x"*1024 + b"\n", 'Error: Password in file "PWFILE" is too long.')

    for proto_ver in [3, 4, 5]:
        do_test(proto_ver, b"secret\n", ['--pw-file', 'PWFILE'], "secret")
        do_test(proto_ver, b"secret\r\n", ['--pw-file', 'PWFILE'], "secret")
        do_test(proto_ver, b"secret", ['--pw-file', 'PWFILE'], "secret")
        do_test(proto_ver, b"pass word\nsecond line\n", ['--pw-file', 'PWFILE'], "pass word")
        do_test(proto_ver, b"secret\n", ['-P', 'other', '--pw-file', 'PWFILE'], "secret")
        do_test(proto_ver, b"secret\n", ['--pw-file', 'PWFILE', '-P', 'other'], "other")
        # The longest password that fits, with and without a line ending.
        do_test(proto_ver, b"x"*1023 + b"\n", ['--pw-file', 'PWFILE'], "x"*1023)
        do_test(proto_ver, b"x"*1023 + b"\r\n", ['--pw-file', 'PWFILE'], "x"*1023)
        do_test(proto_ver, b"x"*1023, ['--pw-file', 'PWFILE'], "x"*1023)
