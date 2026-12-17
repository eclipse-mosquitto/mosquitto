#include <stdlib.h>
#include <string.h>
#include <mosquitto.h>
#include <mosquitto/broker.h>
#include <mosquitto/broker_plugin.h>
#include <mosquitto/mqtt_protocol.h>

static mosquitto_plugin_id_t *plg_id;

MOSQUITTO_PLUGIN_DECLARE_VERSION(5);


/* Only allow clients with a "token" = "secret" user property in their CONNECT. */
static int basic_auth_callback(int event, void *event_data, void *user_data)
{
	struct mosquitto_evt_basic_auth *ed = event_data;
	const mosquitto_property *prop;
	char *name = NULL, *value = NULL;
	bool skip_first = false;
	int rc = MOSQ_ERR_AUTH;

	(void)user_data;

	if(event != MOSQ_EVT_BASIC_AUTH){
		abort();
	}

	prop = ed->properties;
	while((prop = mosquitto_property_read_string_pair(prop, MQTT_PROP_USER_PROPERTY, &name, &value, skip_first))){
		if(!strcmp(name, "token") && !strcmp(value, "secret")){
			rc = MOSQ_ERR_SUCCESS;
		}
		free(name);
		free(value);
		name = NULL;
		value = NULL;
		skip_first = true;
	}

	return rc;
}


int mosquitto_plugin_init(mosquitto_plugin_id_t *identifier, void **user_data, struct mosquitto_opt *opts, int opt_count)
{
	(void)user_data;
	(void)opts;
	(void)opt_count;

	plg_id = identifier;

	return mosquitto_callback_register(plg_id, MOSQ_EVT_BASIC_AUTH, basic_auth_callback, NULL, NULL);
}


int mosquitto_plugin_cleanup(void *user_data, struct mosquitto_opt *opts, int opt_count)
{
	(void)user_data;
	(void)opts;
	(void)opt_count;

	return mosquitto_callback_unregister(plg_id, MOSQ_EVT_BASIC_AUTH, basic_auth_callback, NULL);
}
