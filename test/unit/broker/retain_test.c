/* Tests for retained message storage, expiry, and hierarchy cleanup. */

#include <stdio.h>
#include <string.h>

#include <CUnit/CUnit.h>
#include <CUnit/Basic.h>

#include "mosquitto_broker_internal.h"
#include "utlist.h"

struct mosquitto_db db;


static size_t count_retain_nodes(struct mosquitto__retainhier *head)
{
	struct mosquitto__retainhier *peer, *tmp;
	size_t count = 0;

	HASH_ITER(hh, head, peer, tmp){
		count++;
		count += count_retain_nodes(peer->children);
	}
	return count;
}


static int store_retained_msg(const char *topic, const char *payload, uint32_t expiry_interval)
{
	struct mosquitto__base_msg *base_msg;
	char *local_topic = NULL;
	char **split_topics = NULL;
	uint32_t *p_expiry = NULL;
	int rc;

	base_msg = mosquitto_calloc(1, sizeof(struct mosquitto__base_msg));
	if(!base_msg){
		return MOSQ_ERR_NOMEM;
	}

	base_msg->data.topic = mosquitto_strdup(topic);
	if(!base_msg->data.topic){
		mosquitto_FREE(base_msg);
		return MOSQ_ERR_NOMEM;
	}

	base_msg->data.payloadlen = (uint32_t)strlen(payload);
	if(base_msg->data.payloadlen > 0){
		base_msg->data.payload = mosquitto_malloc(base_msg->data.payloadlen + 1);
		if(!base_msg->data.payload){
			mosquitto_FREE(base_msg->data.topic);
			mosquitto_FREE(base_msg);
			return MOSQ_ERR_NOMEM;
		}
		memcpy(base_msg->data.payload, payload, base_msg->data.payloadlen + 1);
	}

	base_msg->data.retain = true;
	base_msg->data.qos = 0;

	if(expiry_interval > 0){
		p_expiry = &expiry_interval;
	}

	rc = db__message_store(NULL, base_msg, p_expiry, mosq_mo_client);
	if(rc != MOSQ_ERR_SUCCESS){
		return rc;
	}

	rc = sub__topic_tokenise(topic, &local_topic, &split_topics, NULL);
	if(rc != MOSQ_ERR_SUCCESS){
		db__msg_store_remove(base_msg, false);
		return rc;
	}

	rc = retain__store(topic, base_msg, split_topics, false);
	mosquitto_FREE(split_topics);
	mosquitto_FREE(local_topic);

	return rc;
}


static void init_test_db(struct mosquitto__config *config, time_t now_real_s)
{
	memset(&db, 0, sizeof(struct mosquitto_db));
	memset(config, 0, sizeof(struct mosquitto__config));
	db.config = config;
	db.now_s = 1000;
	db.now_real_s = now_real_s;
	CU_ASSERT_EQUAL(db__open(config), MOSQ_ERR_SUCCESS);
}


static void init_test_context(struct mosquitto *context)
{
	memset(context, 0, sizeof(struct mosquitto));
	context->id = "test-client";
	context->protocol = mosq_p_mqtt5;
	context->msgs_out.inflight_maximum = 100;
	context->msgs_out.inflight_quota = 100;
}


static size_t count_queued_outgoing(struct mosquitto *context)
{
	struct mosquitto__client_msg *cmsg;
	size_t count = 0;

	DL_FOREACH(context->msgs_out.inflight, cmsg){
		count++;
	}
	DL_FOREACH(context->msgs_out.queued, cmsg){
		count++;
	}
	return count;
}


static bool has_outgoing_topic(struct mosquitto *context, const char *topic, const char *payload)
{
	struct mosquitto__client_msg *cmsg;

	DL_FOREACH(context->msgs_out.inflight, cmsg){
		if(cmsg->base_msg && cmsg->base_msg->data.topic
				&& strcmp(cmsg->base_msg->data.topic, topic) == 0){
			if(payload == NULL || (cmsg->base_msg->data.payload
					&& strcmp((const char *)cmsg->base_msg->data.payload, payload) == 0)){
				return true;
			}
		}
	}
	DL_FOREACH(context->msgs_out.queued, cmsg){
		if(cmsg->base_msg && cmsg->base_msg->data.topic
				&& strcmp(cmsg->base_msg->data.topic, topic) == 0){
			if(payload == NULL || (cmsg->base_msg->data.payload
					&& strcmp((const char *)cmsg->base_msg->data.payload, payload) == 0)){
				return true;
			}
		}
	}
	return false;
}


static void assert_top_level_roots_preserved(void)
{
	struct mosquitto__retainhier *root = NULL;

	HASH_FIND(hh, db.retains, "", 0, root);
	CU_ASSERT_PTR_NOT_NULL(root);
	if(root){
		CU_ASSERT_PTR_NULL(root->parent);
	}

	root = NULL;
	HASH_FIND(hh, db.retains, "$SYS", strlen("$SYS"), root);
	CU_ASSERT_PTR_NOT_NULL(root);
	if(root){
		CU_ASSERT_PTR_NULL(root->parent);
	}
}


static void TEST_retain_expire_single(void)
{
	struct mosquitto__config config;
	unsigned long baseline_mem;
	struct mosquitto__retainhier *root = NULL;

	init_test_db(&config, 10000);
	baseline_mem = mosquitto_memory_used();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);

	CU_ASSERT_EQUAL(store_retained_msg("test/expired", "payload", 10), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 5);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 1);
#endif

	/* Before expiry: nothing should be removed */
	db.now_real_s = 10009;
	retain__expire(&db.retains);
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 5);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 1);
#endif

	/* At expiry: message and all empty topic hierarchy nodes should be freed */
	db.now_real_s = 10010;
	retain__expire(&db.retains);
	assert_top_level_roots_preserved();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 0);
#endif
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	HASH_FIND(hh, db.retains, "", 0, root);
	CU_ASSERT_PTR_NOT_NULL(root);
	if(root){
		CU_ASSERT_PTR_NULL(root->children);
	}

	db__close();
}


static void TEST_retain_expire_deep_hierarchy(void)
{
	struct mosquitto__config config;
	unsigned long baseline_mem;
	char topic[64];

	init_test_db(&config, 20000);
	baseline_mem = mosquitto_memory_used();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);

	/* Deep normal hierarchy and $SYS hierarchy */
	CU_ASSERT_EQUAL(store_retained_msg("a/b/c/d/e/f", "deep", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("$SYS/test/deep/expired", "sysval", 5), MOSQ_ERR_SUCCESS);

	/* Many unique topics to simulate repeated expiry DoS */
	for(int i=0; i<100; i++){
		snprintf(topic, sizeof(topic), "leak/group/%d/leaf", i);
		CU_ASSERT_EQUAL(store_retained_msg(topic, "x", 5), MOSQ_ERR_SUCCESS);
	}
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 102);
#endif

	db.now_real_s = 20006;
	retain__expire(&db.retains);

	assert_top_level_roots_preserved();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 0);
#endif
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	db__close();
}


static void TEST_retain_expire_mixed_tree(void)
{
	struct mosquitto__config config;
	struct mosquitto context;
	struct mosquitto_subscription sub;
	unsigned long baseline_mem;

	init_test_db(&config, 30000);
	baseline_mem = mosquitto_memory_used();

	/* Mixed siblings, parent/child combinations, and $SYS entries */
	CU_ASSERT_EQUAL(store_retained_msg("root/branch/expired", "e1", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/branch/live", "l1", 20), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/parent_exp", "e2", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/parent_exp/child_live", "l2", 20), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/parent_live", "l3", 20), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/parent_live/child_exp", "e3", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("root/only_exp/a/b", "e4", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("$SYS/broker/live", "sys_live", 20), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("$SYS/broker/expired", "sys_exp", 5), MOSQ_ERR_SUCCESS);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 9);
#endif

	/* First wave: expire t+5 messages, keep t+20 messages */
	db.now_real_s = 30010;
	retain__expire(&db.retains);
	assert_top_level_roots_preserved();
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 4);
#endif

	/* Expected nodes remaining:
	 * top-level: "" and "$SYS" (2)
	 * normal: "" -> "root" -> {"branch" -> "live", "parent_exp" -> "child_live", "parent_live"} (7)
	 * $SYS: "$SYS" -> "broker" -> "live" (3)
	 * Total = 12
	 */
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 12);

	/* Verify only the live messages are delivered */
	init_test_context(&context);
	memset(&sub, 0, sizeof(sub));
	sub.topic_filter = "#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 3);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "root/branch/live", "l1"));
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "root/parent_exp/child_live", "l2"));
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "root/parent_live", "l3"));
	CU_ASSERT_FALSE(has_outgoing_topic(&context, "root/branch/expired", NULL));
	CU_ASSERT_FALSE(has_outgoing_topic(&context, "root/parent_exp", NULL));
	CU_ASSERT_FALSE(has_outgoing_topic(&context, "root/parent_live/child_exp", NULL));
	CU_ASSERT_FALSE(has_outgoing_topic(&context, "root/only_exp/a/b", NULL));
	db__messages_delete(&context, true);

	sub.topic_filter = "$SYS/#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 1);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "$SYS/broker/live", "sys_live"));
	CU_ASSERT_FALSE(has_outgoing_topic(&context, "$SYS/broker/expired", NULL));
	db__messages_delete(&context, true);

	/* Second wave: expire remaining t+20 messages -> entire tree pruned */
	db.now_real_s = 30025;
	retain__expire(&db.retains);
	assert_top_level_roots_preserved();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 0);
#endif
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	db__close();
}


static void TEST_retain_restore_after_expire(void)
{
	struct mosquitto__config config;
	struct mosquitto context;
	struct mosquitto_subscription sub;
	unsigned long baseline_mem;

	init_test_db(&config, 40000);
	baseline_mem = mosquitto_memory_used();

	CU_ASSERT_EQUAL(store_retained_msg("reuse/a/b", "old", 5), MOSQ_ERR_SUCCESS);
	db.now_real_s = 40010;
	retain__expire(&db.retains);
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	/* Re-store a fresh message on the exact same topic */
	CU_ASSERT_EQUAL(store_retained_msg("reuse/a/b", "new", 0), MOSQ_ERR_SUCCESS);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 1);
#endif

	init_test_context(&context);
	memset(&sub, 0, sizeof(sub));
	sub.topic_filter = "reuse/a/b";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 1);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "reuse/a/b", "new"));
	db__messages_delete(&context, true);

	db__close();
}


static void TEST_retain_lazy_expire(void)
{
	struct mosquitto__config config;
	struct mosquitto context;
	struct mosquitto_subscription sub;
	unsigned long baseline_mem;

	init_test_db(&config, 50000);
	baseline_mem = mosquitto_memory_used();

	/* Exact match expiry */
	CU_ASSERT_EQUAL(store_retained_msg("lazy/exact/a/b", "e1", 5), MOSQ_ERR_SUCCESS);
	/* '+' wildcard expiry with live sibling */
	CU_ASSERT_EQUAL(store_retained_msg("lazy/plus/one/leaf", "e2", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("lazy/plus/two/leaf", "live_plus", 30), MOSQ_ERR_SUCCESS);
	/* '#' wildcard expiry with live parent and expired children */
	CU_ASSERT_EQUAL(store_retained_msg("lazy/hash", "live_parent", 30), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("lazy/hash/c1/d1", "e3", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("lazy/hash/c2", "e4", 5), MOSQ_ERR_SUCCESS);
	/* Expired parent with live child */
	CU_ASSERT_EQUAL(store_retained_msg("lazy/pexp", "e5", 5), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(store_retained_msg("lazy/pexp/live", "live_child", 30), MOSQ_ERR_SUCCESS);
	/* $SYS expired topic */
	CU_ASSERT_EQUAL(store_retained_msg("$SYS/lazy/exp", "e6", 5), MOSQ_ERR_SUCCESS);

	db.now_real_s = 50010;
	init_test_context(&context);
	memset(&sub, 0, sizeof(sub));

	/* 1. Exact filter triggers lazy expiry & cleanup of lazy/exact/a/b */
	sub.topic_filter = "lazy/exact/a/b";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 0);

	/* 2. '+' filter triggers lazy expiry of one/leaf, preserves two/leaf */
	sub.topic_filter = "lazy/plus/+/leaf";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 1);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "lazy/plus/two/leaf", "live_plus"));
	db__messages_delete(&context, true);

	/* 3. 'lazy/hash/#' expires c1/d1 and c2, delivers live_parent */
	sub.topic_filter = "lazy/hash/#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 1);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "lazy/hash", "live_parent"));
	db__messages_delete(&context, true);

	/* 4. 'lazy/pexp/#' expires pexp, delivers live_child and keeps pexp as parent */
	sub.topic_filter = "lazy/pexp/#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 1);
	CU_ASSERT_TRUE(has_outgoing_topic(&context, "lazy/pexp/live", "live_child"));
	db__messages_delete(&context, true);

	/* 5. '$SYS/#' lazily expires $SYS/lazy/exp and frees its subtree while preserving top-level '$SYS' */
	sub.topic_filter = "$SYS/#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 0);

#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 3);
#endif
	/* Remaining nodes:
	 * top-level: "", "$SYS" (2)
	 * "" -> "lazy" -> {
	 *     "plus" -> "two" -> "leaf",
	 *     "hash",
	 *     "pexp" -> "live"
	 * } (8)
	 * Total = 10
	 */
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 10);

	/* Now expire the remaining 3 messages lazily via "#" */
	db.now_real_s = 50040;
	sub.topic_filter = "#";
	CU_ASSERT_EQUAL(retain__queue(&context, &sub), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(count_queued_outgoing(&context), 0);
	assert_top_level_roots_preserved();
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
#ifdef WITH_SYS_TREE
	CU_ASSERT_EQUAL(db.retained_count, 0);
#endif
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	/* Subsequent retain__expire is a safe no-op */
	retain__expire(&db.retains);
	CU_ASSERT_EQUAL(count_retain_nodes(db.retains), 2);
	CU_ASSERT_EQUAL(mosquitto_memory_used(), baseline_mem);

	db__close();
}


/* ========================================================================
 * TEST SUITE SETUP
 * ======================================================================== */


int main(int argc, char *argv[])
{
	CU_pSuite test_suite = NULL;
	unsigned int fails;

	UNUSED(argc);
	UNUSED(argv);

	if(CU_initialize_registry() != CUE_SUCCESS){
		printf("Error initializing CUnit registry.\n");
		return 1;
	}

	test_suite = CU_add_suite("Retain", NULL, NULL);
	if(!test_suite){
		printf("Error adding CUnit Retain test suite.\n");
		CU_cleanup_registry();
		return 1;
	}

	if(0
			|| !CU_add_test(test_suite, "Retain expire single", TEST_retain_expire_single)
			|| !CU_add_test(test_suite, "Retain expire deep hierarchy", TEST_retain_expire_deep_hierarchy)
			|| !CU_add_test(test_suite, "Retain expire mixed tree", TEST_retain_expire_mixed_tree)
			|| !CU_add_test(test_suite, "Retain restore after expire", TEST_retain_restore_after_expire)
			|| !CU_add_test(test_suite, "Retain lazy expire", TEST_retain_lazy_expire)
			){

		printf("Error adding Retain CUnit tests.\n");
		CU_cleanup_registry();
		return 1;
	}

	CU_basic_set_mode(CU_BRM_VERBOSE);
	CU_basic_run_tests();
	fails = CU_get_number_of_failures();
	CU_cleanup_registry();

	return (int)fails;
}
