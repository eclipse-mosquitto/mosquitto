add_executable(lib-test
	datatype_read.c
	datatype_write.c
	property_read.c
	property_user_read.c
	property_write.c
	stubs.c
	# main test files
	test.c
	../../../lib/packet_datatypes.c
	../../../lib/packet_mosq.c
	../../../lib/property_mosq.c
	../../../lib/util_mosq.c
)

target_include_directories(lib-test PRIVATE ${mosquitto_SOURCE_DIR}/libcommon)
target_link_libraries(lib-test PRIVATE common-unit-test-header libmosquitto_common)
if(WIN32)
	target_link_libraries(lib-test PRIVATE ${THREADLIB} ws2_32)
endif()
add_test(NAME unit-lib-test COMMAND lib-test)
mosq_test_set_windows_path("unit-lib-test")

if(WITH_STATIC_LIBRARIES AND WITH_LIB_CPP)
	add_executable(static-cpp-test static_cpp_test.cpp)
	target_include_directories(static-cpp-test PRIVATE ${mosquitto_SOURCE_DIR}/include)
	target_link_libraries(static-cpp-test PRIVATE mosquittopp_static cjson)
	add_test(NAME unit-static-cpp-test COMMAND static-cpp-test)
	mosq_test_set_windows_path("unit-static-cpp-test")
endif()
