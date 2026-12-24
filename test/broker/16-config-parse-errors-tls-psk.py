#!/usr/bin/env python3

# Test whether config parse errors are handled

from mosq_test_helper import *
port = mosq_test.get_port()

mosq_test.require_features(["INC_BRIDGE_SUPPORT", "WITH_TLS", "WITH_TLS_PSK"])

conf_file = os.path.basename(__file__).replace('.py', '.conf')

do_test_broker_failure(conf_file, ["bridge_psk string"], port, 3, "Error: The 'bridge_psk' option requires a bridge to be defined first.")
do_test_broker_failure(conf_file, ["bridge_identity string"], port, 3, "Error: The 'bridge_identity' option requires a bridge to be defined first.")

bridge_config=["connection invalid-psk", "address localhost", "topic dummy-topic"]
do_test_broker_failure(conf_file, bridge_config+ ["bridge_psk"], port, 3, "Error: Empty 'bridge_psk' value in configuration.") # Empty bridge_psk in bridge config
do_test_broker_failure(conf_file, bridge_config+ ["bridge_identity"], port, 3, "Error: Empty 'bridge_identity' value in configuration.") # Empty bridge_identity in bridge config
do_test_broker_failure(conf_file, bridge_config+ ["bridge_psk my_psk"], port, 3, "Error: Invalid bridge configuration: missing bridge_identity.") # Missing bridge_identity in bridge config
do_test_broker_failure(conf_file, bridge_config+ ["bridge_identity my_identity"], port, 3, "Error: Invalid bridge configuration: missing bridge_psk.") # Missing bridge_psk in bridge config

listener_config = [f"listener {port}"]
for cert_option in ["cafile ca.crt", "capath certs", "certfile server.crt", "keyfile server.key"]:
    do_test_broker_failure(conf_file, listener_config + [cert_option, "psk_hint hint"], port, 3, "Error: Cannot use both certificate and psk encryption in a single listener.")
    do_test_broker_failure(conf_file, listener_config + ["psk_hint hint", cert_option], port, 3, "Error: Cannot use both certificate and psk encryption in a single listener.")

bridge_psk = bridge_config + ["bridge_identity identity", "bridge_psk abcd"]
do_test_broker_failure(conf_file, bridge_psk + ["bridge_tls_use_os_certs true"], port, 3, "Error: 'bridge_tls_use_os_certs': Cannot use both certificate and psk encryption in a single bridge.")
do_test_broker_failure(conf_file, bridge_config + ["bridge_tls_use_os_certs true", "bridge_identity identity"], port, 3, "Error: 'bridge_identity': Cannot use both certificate and identity encryption in a single bridge.")
do_test_broker_failure(conf_file, bridge_psk + ["bridge_require_ocsp true"], port, 3, "Error: 'bridge_require_ocsp': Cannot use both certificate and psk encryption in a single bridge.")
do_test_broker_failure(conf_file, bridge_config + ["bridge_require_ocsp true", "bridge_psk abcd"], port, 3, "Error: 'bridge_psk': Cannot use both certificate and identity encryption in a single bridge.")


exit(0)
