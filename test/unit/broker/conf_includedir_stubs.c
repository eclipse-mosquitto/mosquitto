#include "config.h"

#include <stdarg.h>

#include "mosquitto_broker_internal.h"


int log__printf(struct mosquitto *mosq, unsigned int priority, const char *fmt, ...)
{
	UNUSED(mosq);
	UNUSED(priority);
	UNUSED(fmt);
	return 0;
}
