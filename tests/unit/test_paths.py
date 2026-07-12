from truthforge.paths import CONFIG_DIR, DATA_DIR, OUTPUTS_DIR, REPOSITORY_ROOT


def test_repository_paths_resolve_from_flattened_application_root():
    assert (REPOSITORY_ROOT / "pyproject.toml").is_file()
    assert CONFIG_DIR == REPOSITORY_ROOT / "config"
    assert DATA_DIR == REPOSITORY_ROOT / "data"
    assert OUTPUTS_DIR == REPOSITORY_ROOT / "outputs"
