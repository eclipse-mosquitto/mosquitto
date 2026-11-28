#!/usr/bin/env python3
# Only a normal DISCONNECT suppresses the Will; invalid reasons are rejected.
from mosq_test_helper import *

port = mosq_test.get_port()
failures = []
with MosquittoBroker(port=port):
    with mosq_test.do_client_connect(
        mqtt_packets.gen_connect('watcher', proto_ver=5),
        mqtt_packets.gen_connack(rc=0, proto_ver=5),
        port=port,
        timeout=2,
    ) as watcher:
        mosq_test.do_send_receive(
            watcher,
            mqtt_packets.gen_subscribe(1, 'will/reason', 0, proto_ver=5),
            mqtt_packets.gen_suback(1, 0, proto_ver=5),
            'subscribe',
        )
        # Table 3-10: client reasons, server-only reasons, and undefined values.
        valid = [0x00, 0x04, 0x80, 0x81, 0x82, 0x83, 0x90, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99]
        for reason in valid + [0x01, 0x87, 0x89, 0x9F, 0xFF]:
            try:
                payload = str(reason)
                with mosq_test.do_client_connect(
                    mqtt_packets.gen_connect(
                        'will-client',
                        proto_ver=5,
                        will_topic='will/reason',
                        will_payload=payload.encode(),
                    ),
                    mqtt_packets.gen_connack(rc=0, proto_ver=5),
                    port=port,
                    timeout=2,
                ) as client:
                    client.sendall(mqtt_packets.gen_disconnect(reason_code=reason, proto_ver=5))
                    if reason not in valid:
                        mosq_test.expect_packet(
                            client,
                            'protocol error',
                            mqtt_packets.gen_disconnect(
                                reason_code=0x81 if reason in [0x01, 0xFF] else 0x82, proto_ver=5
                            ),
                        )
                    assert client.recv(1) == b''
                if reason != 0:
                    mosq_test.expect_packet(
                        watcher,
                        'will',
                        mqtt_packets.gen_publish(
                            'will/reason', qos=0, payload=payload, proto_ver=5
                        ),
                    )
                mosq_test.do_send_receive(
                    watcher,
                    mqtt_packets.gen_pingreq(),
                    mqtt_packets.gen_pingresp(),
                    'no extra will',
                )
            except Exception as e:
                failures.append((reason, repr(e)))
                print('FAIL', failures[-1])
assert not failures, failures
