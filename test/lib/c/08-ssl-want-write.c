#include "path_helper.h"
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <mosquitto.h>

static int result = -1;

static void on_connect(struct mosquitto *mosq, void *obj, int rc)
{
	(void)obj;
	if(rc || mosquitto_want_write(mosq)){
		exit(1);
	}

	/* Queue a real packet without immediately writing it. */
	mosquitto_threaded_set(mosq, true);
	if(mosquitto_publish(mosq, NULL, "write-interest", 4, "test", 0, false)
			|| !mosquitto_want_write(mosq)){
		exit(1);
	}
	mosquitto_threaded_set(mosq, false);
}

static void on_publish(struct mosquitto *mosq, void *obj, int mid)
{
	(void)mosq;
	(void)obj;
	(void)mid;
	result = 0;
}

int main(int argc, char *argv[])
{
	struct mosquitto *mosq;
	char cafile[4096];
	int rc;

	if(argc != 2) return 1;
	mosquitto_lib_init();
	mosq = mosquitto_new("08-ssl-want-write", true, NULL);
	if(!mosq) return 1;
	cat_sourcedir_with_relpath(cafile, "/../../ssl/test-root-ca.crt");
	if(mosquitto_tls_set(mosq, cafile, NULL, NULL, NULL, NULL)) return 1;
	mosquitto_connect_callback_set(mosq, on_connect);
	mosquitto_publish_callback_set(mosq, on_publish);
	rc = mosquitto_connect(mosq, "localhost", atoi(argv[1]), 60);
	if(rc) return rc;

	/* The server has not started its TLS handshake yet. CONNECT is queued,
	 * but writing it must wait for the server's handshake response. */
	if(mosquitto_want_write(mosq)){
		fprintf(stderr, "write requested while waiting for the TLS server\n");
		return 1;
	}
	puts("waiting for TLS server");
	fflush(stdout);

	while(result == -1){
		rc = mosquitto_loop(mosq, 1000, 1);
		if(rc && result == -1) return rc;
	}
	mosquitto_destroy(mosq);
	mosquitto_lib_cleanup();
	return result;
}
