from src.thumbnail_service import thumbnail_dimensions


def test_player_asset_uses_cover_thumbnail_for_game_cards():
    assert thumbnail_dimensions(900, 1200) == (320, 180, "cover")


def test_thumbnail_uploads_resized_bytes_before_signing_download():
    from io import BytesIO
    from src.thumbnail_service import (
        create_thumbnail, PlayerAsset, LiveEvent, ModerationQueue, ThumbnailRequest,
    )

    class Client:
        def __init__(self):
            self.calls = []
            self.stored = False

        def request(self, method, path, body=None):
            self.calls.append((method, path, body))
            if path == '/v1/image/upload':
                return {'data': {'image_id': 'source-image'}}
            if path == '/v1/image/delete/source-image':
                assert method == 'DELETE'
                return {'data': {'deleted': True}}
            if path == '/v1/image/resize':
                assert body['image'] == {'image_id': 'source-image'}
                return {'data': {'url': 'https://images.example/resize'}}
            if path == '/v1/storage/bucket/create':
                return {'data': {}}
            assert path.endswith('/game-thumbnails/card.webp')
            if body['op'] == 'put':
                return {'data': {'url': 'https://storage.example/upload', 'method': 'PUT',
                                 'headers': {'Content-Type': 'image/webp'}}}
            assert self.stored
            return {'data': {'url': 'https://storage.example/download'}}

        def opener(self, request):
            if isinstance(request, str):
                assert request == 'https://images.example/resize'
                return BytesIO(b'resized-webp')
            assert request.full_url == 'https://storage.example/upload'
            assert request.method == 'PUT'
            assert request.data == b'resized-webp'
            assert not request.has_header('Authorization')
            self.stored = True
            return BytesIO(b'')

    client = Client()
    request = ThumbnailRequest(PlayerAsset('asset', 'source.png', b'original'),
                               LiveEvent('event', 'card.webp'), ModerationQueue('queue'))
    assert create_thumbnail(client, request) == 'https://storage.example/download'
    assert client.calls[2] == ('DELETE', '/v1/image/delete/source-image', None)


def test_uploaded_source_is_deleted_when_resize_fails():
    import pytest
    from src.thumbnail_service import (
        create_thumbnail, PlayerAsset, LiveEvent, ModerationQueue, ThumbnailRequest,
    )

    class Client:
        deleted = False

        def request(self, method, path, body=None):
            if path == '/v1/image/upload':
                return {'data': {'image_id': 'source-image'}}
            if path == '/v1/image/resize':
                raise RuntimeError('resize failed')
            assert (method, path) == ('DELETE', '/v1/image/delete/source-image')
            self.deleted = True
            return {'data': {'deleted': True}}

    client = Client()
    request = ThumbnailRequest(PlayerAsset('asset', 'source.png', b'original'),
                               LiveEvent('event', 'card.webp'), ModerationQueue('queue'))
    with pytest.raises(RuntimeError, match='resize failed'):
        create_thumbnail(client, request)
    assert client.deleted
