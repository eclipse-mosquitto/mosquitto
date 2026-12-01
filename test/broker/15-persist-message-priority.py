#!/usr/bin/env python3

# Preserve the order of outstanding transmissions across a SQLite restart,
# including when the subscriber no longer opts in to message priority.
from mosq_test_helper import *
import importlib.util

persist_help = persist_module()
port, _ = mosq_test.get_port(2)

spec = importlib.util.spec_from_file_location(
    "message_priority", source_dir / "03-publish-message-priority.py")
priority_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(priority_test)

for qos in (1, 2):
    for window in (2, 64):
        priority_test.do_mid_wrap_test(
            qos, opt_out=True, window=window, restart=True, port=port,
            persistence_plugin=mosq_paths.plugin_persist_sqlite)
