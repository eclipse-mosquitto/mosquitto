#include "config.h"

#include <CUnit/Basic.h>
#include <CUnit/CUnit.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "mosquitto.h"

int config__get_dir_files(const char *include_dir, char ***files, int *file_count);


static void TEST_include_names_and_order(void)
{
	char dirname[] = "includedir-XXXXXX";
	char path[256];
	char **files = NULL;
	int file_count = 0;
	FILE *fptr;
	char *dir;

	dir = mkdtemp(dirname);
	CU_ASSERT_PTR_NOT_NULL(dir);
	if(!dir) return;

	const char *names[] = {".conf", "aBx.conf", "abW.conf"};
	for(size_t i=0; i<sizeof(names)/sizeof(names[0]); i++){
		snprintf(path, sizeof(path), "%s/%s", dirname, names[i]);
		fptr = fopen(path, "wb");
		CU_ASSERT_PTR_NOT_NULL(fptr);
		if(fptr) fclose(fptr);
	}

	CU_ASSERT_EQUAL(config__get_dir_files(dirname, &files, &file_count), MOSQ_ERR_SUCCESS);
	CU_ASSERT_EQUAL(file_count, 3);
	if(file_count == 3){
		snprintf(path, sizeof(path), "%s/.conf", dirname);
		CU_ASSERT_STRING_EQUAL(files[0], path);
		snprintf(path, sizeof(path), "%s/abW.conf", dirname);
		CU_ASSERT_STRING_EQUAL(files[1], path);
		snprintf(path, sizeof(path), "%s/aBx.conf", dirname);
		CU_ASSERT_STRING_EQUAL(files[2], path);
	}

	for(int i=0; i<file_count; i++){
		unlink(files[i]);
		mosquitto_free(files[i]);
	}
	mosquitto_free(files);
	rmdir(dirname);
}


int main(int argc, char *argv[])
{
	CU_pSuite suite;
	unsigned int fails;

	UNUSED(argc);
	UNUSED(argv);
	if(CU_initialize_registry() != CUE_SUCCESS) return 1;
	suite = CU_add_suite("Config include directory", NULL, NULL);
	if(!suite || !CU_add_test(suite, "Names and order", TEST_include_names_and_order)){
		CU_cleanup_registry();
		return 1;
	}
	CU_basic_set_mode(CU_BRM_VERBOSE);
	CU_basic_run_tests();
	fails = CU_get_number_of_failures();
	CU_cleanup_registry();
	return (int)fails;
}
