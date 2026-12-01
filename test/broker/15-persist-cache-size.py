#!/usr/bin/env python3

# Check that the SQLite page cache option accepts valid sizes, rejects
# invalid sizes, and does not prevent persistent sessions being restored.

from mosq_test_helper import *
persist_help = persist_module()

port, _ = mosq_test.get_port(2)
conf_file = os.path.basename(__file__).replace('.py', '.conf')
persist_help.init(port)

connect_packet = mqtt_packets.gen_connect("persist-cache-size", proto_ver=4, clean_session=False)
broker = None
try:
    for i, size in enumerate((None, 0, 32768, 1)):
        config = {} if size is None else {"plugin_opt_cache_size_kib": size}
        persist_help.write_config(conf_file, port, config)
        broker = mosq_test.start_broker(filename=os.path.basename(__file__), use_conf=True, port=port)
        connack = mqtt_packets.gen_connack(rc=0, flags=int(i != 0), proto_ver=4)
        with mosq_test.do_client_connect(connect_packet, connack, timeout=5, port=port) as sock:
            mosq_test.do_ping(sock)
        rc, log = mosq_test.terminate_broker(broker)
        if rc or broker.returncode != 0:
            raise AssertionError(log)
        broker = None
        persist_help.check_counts(port, clients=1)

    for size in ("-1", "abc", "32MiB", "1.5", "2147483648", "999999999999999999999999"):
        persist_help.write_config(conf_file, port, {"plugin_opt_cache_size_kib": size})
        broker = mosq_test.start_broker(filename=os.path.basename(__file__), use_conf=True, port=port, expect_fail=True)
        log = mosq_test.broker_log(broker)
        if broker.returncode == 0 or "Invalid 'plugin_opt_cache_size_kib'" not in log:
            raise AssertionError(log)
        broker = None
finally:
    if broker is not None and broker.poll() is None:
        mosq_test.terminate_broker(broker)
    os.remove(conf_file)
    if persist_help.cleanup(port):
        raise AssertionError("SQLite database cleanup failed")
