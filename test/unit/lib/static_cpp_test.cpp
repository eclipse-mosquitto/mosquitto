#include <mosquitto/libmosquittopp.h>
int main() {
    if(mosqpp::lib_init() != MOSQ_ERR_SUCCESS) return 1;
    {
        mosqpp::mosquittopp client("static-smoke", true);
        if(client.username_pw_set("test", "test") != MOSQ_ERR_SUCCESS) return 2;
    }
    return mosqpp::lib_cleanup();
}
