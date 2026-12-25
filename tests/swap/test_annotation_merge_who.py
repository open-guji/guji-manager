from guji_manager.output.annotation_merge import public_who


def test_public_who():
    assert public_who("member:ABCD1234") == "web"
    assert public_who("anon:0123456789abcdef") == "web"
    assert public_who("KX") == "KX"
    assert public_who("") == "web" and public_who(None) == "web"
