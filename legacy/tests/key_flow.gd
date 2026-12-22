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
	require(game.subject == game.items[0]["node"], "reference must be the collectible")
	game.player.position = game.goal_pos
	game._check_goal_and_items()
	require(game.state == "playing", "locked door allowed entry")
	game.player.position = game.subject.position
	game._check_items()
	require(game.score == 1 and not game.subject.visible, "pickup failed")
	game.player.position = game.goal_pos
	game._check_goal_and_items()
	require(game.state == "won", "unlock failed")
	game._restart()
	require(game.state == "playing" and game.score == 0 and game.subject.visible, "reset failed")
	game.time_left = 0.0
	game._process(0.016)
	require(game.state == "lost", "timer failed")
	await create_timer(1.6).timeout
	game.queue_free()
	await process_frame
	await process_frame
	print("KEY_FLOW_OK")
	quit()
