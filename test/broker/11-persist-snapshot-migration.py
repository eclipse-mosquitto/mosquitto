#!/usr/bin/env python3
# Migrate real anonymous/named sessions and queued messages into SQLite.
from mosq_test_helper import *
import tempfile
import shutil
import sqlite3

mosq_test.require_features(['WITH_PERSISTENCE', 'WITH_PLUGINS', 'WITH_PLUGIN_PERSIST_SQLITE'])


def check(username):
    port = mosq_test.get_port()
    with tempfile.TemporaryDirectory(prefix='migration-', dir='.') as directory:
        directory = Path(directory).resolve()
        conf = {
            'allow_anonymous': 'true',
            'persistence': 'true',
            'persistence_location': str(directory) + '/',
        }
        connect = mqtt_packets.gen_connect(
            'reader', username=username, clean_session=False, proto_ver=5, session_expiry=300
        )
        with MosquittoBroker(
            port=port, config=conf, config_file_name=str(directory / 'snapshot.conf')
        ):
            with mosq_test.do_client_connect(
                connect, mqtt_packets.gen_connack(rc=0, proto_ver=5), port=port
            ) as reader:
                mosq_test.do_send_receive(
                    reader,
                    mqtt_packets.gen_subscribe(1, 'migration', 1, proto_ver=5),
                    mqtt_packets.gen_suback(1, 1, proto_ver=5),
                    'subscribe',
                )
                reader.sendall(mqtt_packets.gen_disconnect(proto_ver=5))
                assert reader.recv(1) == b''
            with mosq_test.do_client_connect(
                mqtt_packets.gen_connect('writer', username=username, proto_ver=5),
                mqtt_packets.gen_connack(rc=0, proto_ver=5),
                port=port,
            ) as writer:
                mosq_test.do_send_receive(
                    writer,
                    mqtt_packets.gen_publish(
                        'migration', qos=1, mid=10, payload='saved payload', proto_ver=5
                    ),
                    mqtt_packets.gen_puback(10, proto_ver=5),
                    'publish',
                )
        script = source_dir.parent.parent / 'plugins/persist-sqlite/migrate_to_persist_sqlite.py'
        shutil.copy(script, directory / 'migrate.py')
        result = subprocess.run(
            [
                sys.executable,
                str(directory / 'migrate.py'),
                '--persistence-db',
                str(directory / 'mosquitto.db'),
                '--dump-tool',
                str(mosq_paths.mosquitto_db_dump),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        with sqlite3.connect(directory / 'mosquitto.sqlite3') as db:
            assert db.execute(
                'SELECT username FROM clients WHERE client_id="reader"'
            ).fetchone() == (username,)
            assert db.execute(
                'SELECT COUNT(*) FROM client_msgs c JOIN base_msgs b USING(store_id)'
            ).fetchone() == (1,)
            assert db.execute('SELECT payloadlen, payload FROM base_msgs').fetchone() == (
                13,
                b'saved payload',
            )
        conf = {
            'allow_anonymous': 'true',
            'plugin': mosq_paths.plugin_persist_sqlite,
            'plugin_opt_db_file': directory / 'mosquitto.sqlite3',
        }
        with MosquittoBroker(
            port=port, config=conf, config_file_name=str(directory / 'sqlite.conf')
        ):
            with mosq_test.do_client_connect(
                connect, mqtt_packets.gen_connack(rc=0, flags=1, proto_ver=5), port=port, timeout=3
            ) as reader:
                mosq_test.expect_packet(
                    reader,
                    'migrated message',
                    mqtt_packets.gen_publish(
                        'migration', qos=1, mid=1, payload='saved payload', proto_ver=5
                    ),
                )
                reader.sendall(mqtt_packets.gen_puback(1, proto_ver=5))
                mosq_test.do_send_receive(
                    reader, mqtt_packets.gen_pingreq(), mqtt_packets.gen_pingresp(), 'completion'
                )


failures = []
for username in [None, 'named-user']:
    try:
        check(username)
        print('PASS username:', username)
    except Exception as e:
        failures.append((username, repr(e)))
        print('FAIL', failures[-1])
assert not failures, failures
