# Test suite for GMSchema
extends SceneTree

func _init():
	var schema = GMSchema.new({"speed": 5.0, "power": 10.0, "optional": null})
	
	print("Test 1: Basic Validation")
	var data1 = {"speed": 7.0, "power": 12.0, "optional": "hello"}
	var res1 = schema.validate(data1)
	assert(res1["speed"] == 7.0, "Speed should be 7.0")
	assert(res1["power"] == 12.0, "Power should be 12.0")
	assert(res1["optional"] == "hello", "Optional should be hello")
	print("Test 1 Passed")

	print("Test 2: Defaults")
	var data2 = {"speed": 7.0}
	var res2 = schema.validate(data2)
	assert(res2["speed"] == 7.0, "Speed should be 7.0")
	assert(res2["power"] == 10.0, "Power should be default 10.0")
	assert(res2["optional"] == null, "Optional should be null")
	print("Test 2 Passed")

	print("Test 3: Mapping")
	var data3 = {"src_speed": 8.0, "src_power": 15.0}
	var mapping = {"speed": "src_speed", "power": "src_power"}
	var res3 = schema.map(data3, mapping)
	assert(res3["speed"] == 8.0, "Mapped speed should be 8.0")
	assert(res3["power"] == 15.0, "Mapped power should be 15.0")
	assert(res3["optional"] == null, "Optional should be null")
	print("Test 3 Passed")

	print("Test 4: Mapping without explicit map (direct match)")
	var data4 = {"speed": 9.0, "extra": 100}
	var res4 = schema.map(data4)
	assert(res4["speed"] == 9.0, "Speed should be 9.0")
	assert(not res4.has("extra"), "Extra should be filtered out")
	assert(res4["power"] == 10.0, "Power should be default 10.0")
	print("Test 4 Passed")

	print("\nALL GMSchema TESTS PASSED")
	quit()
