#include <cassert>
#include <cstdio>
#include "rights_cache.h"

#ifdef CO2_PIO_NATIVE
#include <unity.h>
#define CHECK(condition) TEST_ASSERT_TRUE(condition)
#else
#define CHECK(condition) assert(condition)
#endif

void waits_for_valid_config_on_boot() {
    RightsCache rights;
    CHECK(!rights.mayMeasure(0));
    CHECK(!rights.maySend(0));
    rights.updateFromServer(true, 1000);
    CHECK(rights.mayMeasure(1000));
    CHECK(rights.maySend(1000));
    const RightsCache rebooted;
    CHECK(!rebooted.mayMeasure(2000));
}

void keeps_measuring_without_sending_until_the_deadline() {
    RightsCache rights;
    rights.updateFromServer(true, 1000);
    rights.connectionLost();
    CHECK(!rights.maySend(1001));
    CHECK(rights.mayMeasure(600000));
    CHECK(rights.remainingMs(600000) == 1000);
    CHECK(rights.remainingMs(601000) == 0);
    CHECK(!rights.mayMeasure(601000));
    CHECK(!rights.mayMeasure(602000));
}

void reconnect_requires_a_new_config_before_sending() {
    RightsCache rights;
    rights.updateFromServer(true, 1000);
    rights.connectionLost();
    CHECK(rights.mayMeasure(3000));
    CHECK(!rights.maySend(3000));
    rights.updateFromServer(true, 4000);
    CHECK(rights.maySend(4000));
    CHECK(rights.mayMeasure(603999));
}

void explicit_refusal_removes_cached_rights_immediately() {
    RightsCache rights;
    rights.updateFromServer(true, 1000);
    rights.updateFromServer(false, 2000);
    CHECK(!rights.mayMeasure(2000));
    CHECK(!rights.maySend(2000));
    rights.updateFromServer(true, 3000);
    rights.revoke();
    CHECK(!rights.mayMeasure(3000));
    CHECK(!rights.maySend(3000));
}

int main() {
#ifdef CO2_PIO_NATIVE
    UNITY_BEGIN();
    RUN_TEST(waits_for_valid_config_on_boot);
    RUN_TEST(keeps_measuring_without_sending_until_the_deadline);
    RUN_TEST(reconnect_requires_a_new_config_before_sending);
    RUN_TEST(explicit_refusal_removes_cached_rights_immediately);
    return UNITY_END();
#else
    waits_for_valid_config_on_boot();
    keeps_measuring_without_sending_until_the_deadline();
    reconnect_requires_a_new_config_before_sending();
    explicit_refusal_removes_cached_rights_immediately();
    std::puts("4 rights-cache scenarios passed");
#endif
}
