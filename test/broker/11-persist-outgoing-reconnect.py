#!/usr/bin/env python3
# Restored outgoing handshakes must resume with the same state and DUP flag.
from mosq_test_helper import *
import tempfile

mosq_test.require_features(['WITH_PERSISTENCE', 'WITH_PLUGINS', 'WITH_PLUGIN_PERSIST_SQLITE'])


def check(backend, restart, qos):
    port = mosq_test.get_port()
    with tempfile.TemporaryDirectory(prefix='persist-resume-', dir='.') as directory:
        directory = Path(directory).resolve()
        conf = {'allow_anonymous': 'true'}
        if backend == 'sqlite':
            conf.update(
                plugin=mosq_paths.plugin_persist_sqlite,
                plugin_opt_db_file=directory / 'messages.sqlite3',
            )
        else:
            conf.update(persistence='true', persistence_location=str(directory) + '/')
        broker = MosquittoBroker(
            port=port,
            config=conf,
            remove_files=False,
            config_file_name=str(directory / 'broker.conf'),
        )
        connect = mqtt_packets.gen_connect(
            'persistent-reader', clean_session=False, proto_ver=5, session_expiry=300
        )
        with broker:
            with mosq_test.do_client_connect(
                connect, mqtt_packets.gen_connack(rc=0, proto_ver=5), port=port
            ) as reader:
                mosq_test.do_send_receive(
                    reader,
                    mqtt_packets.gen_subscribe(1, 'resume', qos, proto_ver=5),
                    mqtt_packets.gen_suback(1, qos, proto_ver=5),
                    'subscribe',
                )
                with mosq_test.do_client_connect(
                    mqtt_packets.gen_connect('writer', proto_ver=5),
                    mqtt_packets.gen_connack(rc=0, proto_ver=5),
                    port=port,
                ) as writer:
                    mosq_test.do_send_receive(
                        writer,
                        mqtt_packets.gen_publish(
                            'resume', qos=qos, mid=10, payload='value', proto_ver=5
                        ),
                        (
                            mqtt_packets.gen_puback(10, proto_ver=5)
                            if qos == 1
                            else mqtt_packets.gen_pubrec(10, proto_ver=5)
                        ),
                        'publish',
                    )
                    if qos == 2:
                        mosq_test.do_send_receive(
                            writer,
                            mqtt_packets.gen_pubrel(10, proto_ver=5),
                            mqtt_packets.gen_pubcomp(10, proto_ver=5),
                            'writer complete',
                        )
                expected = mqtt_packets.gen_publish(
                    'resume', qos=qos, mid=1, payload='value', proto_ver=5
                )
                mosq_test.expect_packet(reader, 'first delivery', expected)
                if qos == 2:
                    mosq_test.do_send_receive(
                        reader,
                        mqtt_packets.gen_pubrec(1, proto_ver=5),
                        mqtt_packets.gen_pubrel(1, proto_ver=5),
                        'pubrel',
                    )
            if restart:
                broker.stop()
                broker.start()
            with mosq_test.do_client_connect(
                connect, mqtt_packets.gen_connack(rc=0, flags=1, proto_ver=5), port=port
            ) as reader:
                expected = mqtt_packets.gen_publish(
                    'resume', qos=qos, mid=1, payload='value', dup=True, proto_ver=5
                )
                if qos == 2:
                    expected = mqtt_packets.gen_pubrel(1, proto_ver=5)
                mosq_test.expect_packet(reader, 'resumed delivery', expected)
                reader.sendall(
                    mqtt_packets.gen_puback(1, proto_ver=5)
                    if qos == 1
                    else mqtt_packets.gen_pubcomp(1, proto_ver=5)
                )
                mosq_test.do_send_receive(
                    reader, mqtt_packets.gen_pingreq(), mqtt_packets.gen_pingresp(), 'completion'
                )


failures = []
for backend in ['snapshot', 'sqlite']:
    for restart in [False, True]:
        for qos in [1, 2]:
            try:
                check(backend, restart, qos)
                print(f'PASS {backend=} {restart=} {qos=}')
            except Exception as e:
                failures.append((backend, restart, qos, repr(e)))
                print('FAIL', failures[-1])
assert not failures, failures
