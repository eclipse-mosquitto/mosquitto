/*
Copyright (c) 2009-2021 Roger Light <roger@atchoo.org>

All rights reserved. This program and the accompanying materials
are made available under the terms of the Eclipse Public License 2.0
and Eclipse Distribution License v1.0 which accompany this distribution.

The Eclipse Public License is available at
   https://www.eclipse.org/legal/epl-2.0/
and the Eclipse Distribution License is available at
  http://www.eclipse.org/org/documents/edl-v10.php.

SPDX-License-Identifier: EPL-2.0 OR BSD-3-Clause

Contributors:
   Roger Light - initial implementation and documentation.
*/

#include "config.h"

#include "mosquitto_broker_internal.h"
#include "mosquitto/mqtt_protocol.h"
#include "packet_mosq.h"
#include "property_mosq.h"
#include "send_mosq.h"
#include "util_mosq.h"
#include "will_mosq.h"


int handle__disconnect(struct mosquitto *context)
{
	int rc;
	uint8_t reason_code = 0;
	mosquitto_property *properties = NULL;

	if(!context){
		return MOSQ_ERR_INVAL;
	}

	if(context->protocol == mosq_p_mqtt311 || context->protocol == mosq_p_mqtt5){
		if((context->in_packet.command&0x0F) != 0x00){
			log__printf(NULL, MOSQ_LOG_INFO, "Protocol error from %s: DISCONNECT packet with incorrect flags %02X.",
					context->id, context->in_packet.command);
			return MOSQ_ERR_PROTOCOL;
		}
	}

	if(context->protocol == mosq_p_mqtt5 && context->in_packet.remaining_length > 0){
		rc = packet__read_byte(&context->in_packet, &reason_code);
		if(rc){
			return rc;
		}

		switch(reason_code){
			case MQTT_RC_SUCCESS:
			case MQTT_RC_DISCONNECT_WITH_WILL_MSG:
			case MQTT_RC_UNSPECIFIED:
			case MQTT_RC_MALFORMED_PACKET:
			case MQTT_RC_PROTOCOL_ERROR:
			case MQTT_RC_IMPLEMENTATION_SPECIFIC:
			case MQTT_RC_TOPIC_NAME_INVALID:
			case MQTT_RC_RECEIVE_MAXIMUM_EXCEEDED:
			case MQTT_RC_TOPIC_ALIAS_INVALID:
			case MQTT_RC_PACKET_TOO_LARGE:
			case MQTT_RC_MESSAGE_RATE_TOO_HIGH:
			case MQTT_RC_QUOTA_EXCEEDED:
			case MQTT_RC_ADMINISTRATIVE_ACTION:
			case MQTT_RC_PAYLOAD_FORMAT_INVALID:
				break;
			/* These DISCONNECT reasons may only be sent by the server. */
			case MQTT_RC_NOT_AUTHORIZED:
			case MQTT_RC_SERVER_BUSY:
			case MQTT_RC_SERVER_SHUTTING_DOWN:
			case MQTT_RC_KEEP_ALIVE_TIMEOUT:
			case MQTT_RC_SESSION_TAKEN_OVER:
			case MQTT_RC_TOPIC_FILTER_INVALID:
			case MQTT_RC_RETAIN_NOT_SUPPORTED:
			case MQTT_RC_QOS_NOT_SUPPORTED:
			case MQTT_RC_USE_ANOTHER_SERVER:
			case MQTT_RC_SERVER_MOVED:
			case MQTT_RC_SHARED_SUBS_NOT_SUPPORTED:
			case MQTT_RC_CONNECTION_RATE_EXCEEDED:
			case MQTT_RC_MAXIMUM_CONNECT_TIME:
			case MQTT_RC_SUBSCRIPTION_IDS_NOT_SUPPORTED:
			case MQTT_RC_WILDCARD_SUBS_NOT_SUPPORTED:
				return MOSQ_ERR_PROTOCOL;
			default:
				return MOSQ_ERR_MALFORMED_PACKET;
		}

		if(context->in_packet.remaining_length > 1){
			rc = property__read_all(CMD_DISCONNECT, &context->in_packet, &properties);
			if(rc){
				return rc;
			}
		}
	}
	rc = property__process_disconnect(context, &properties);
	if(rc){
		mosquitto_property_free_all(&properties);
		return rc;
	}
	mosquitto_property_free_all(&properties); /* FIXME - TEMPORARY UNTIL PROPERTIES PROCESSED */

	if(context->in_packet.pos != context->in_packet.remaining_length){
		log__printf(NULL, MOSQ_LOG_INFO, "Protocol error from %s: DISCONNECT packet with overlong remaining length (%d:%d).",
				context->id, context->in_packet.pos, context->in_packet.remaining_length);
		return MOSQ_ERR_PROTOCOL;
	}
	log__printf(NULL, MOSQ_LOG_DEBUG, "Received DISCONNECT from %s", context->id);
	if(reason_code != MQTT_RC_SUCCESS){
		mosquitto__set_state(context, mosq_cs_disconnect_with_will);
	}else{
		will__clear(context);
		mosquitto__set_state(context, mosq_cs_disconnecting);
	}
	do_disconnect(context, MOSQ_ERR_SUCCESS);
	return MOSQ_ERR_SUCCESS;
}
