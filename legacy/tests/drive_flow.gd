extends SceneTree

func _initialize() -> void:
	call_deferred("exercise")

func require(condition: bool, what: String) -> void:
	if not condition:
		push_error(what)
		quit(1)

func exercise() -> void:
	var game = load("res://main.tscn").instantiate()
	root.add_child(game)
	await process_frame
	await process_frame
	game._start_game()
	var mount = game.subject.get_node("Visual/ModelMount")
	require(absf(absf(mount.rotation_degrees.y) - 180.0) < 0.01, "model heading")
	var start = game.player.position
	game._drive(0.2, 1, 0, false)
	require(game.drive_speed > 0 and game.drive_speed < game.speed, "acceleration")
	require(game.player.position.z < start.z, "forward")
	game._drive(0.45, 1, 1, false)
	require(game.player.position.x > start.x + 0.2, "right turn")
	game._drive(0.45, 0, 0, true)
	require(is_zero_approx(game.drive_speed), "stop")
	var before = game.player.position
	var front = game.player.transform.basis.z
	game._drive(0.3, -1, 0, false)
	require((game.player.position - before).dot(front) < 0, "reverse")
	game._restart()
	require(is_zero_approx(game.drive_speed) and game.player.position == start, "restart")
	await create_timer(0.5).timeout
	game.queue_free()
	await process_frame
	await process_frame
	print("DRIVE_FLOW_OK")
	quit()
