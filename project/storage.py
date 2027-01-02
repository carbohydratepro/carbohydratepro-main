"""配信用ファイルの名前解決と保存設定。"""

from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


class ManifestStaticFilesStorageLax(ManifestStaticFilesStorage):
    """
    ManifestStaticFilesStorage のカスタム版。
    - manifest_strict=False: manifest 未登録時は保存先のファイルからハッシュを計算する
    - 保存先の実体が必要なため、テスト前にも collectstatic を実行する
    - DEBUG=True でもハッシュを付与する（デフォルトでは DEBUG 時はスキップされる）
    静的ファイルのURLにコンテンツハッシュを付与し、ブラウザキャッシュを自動無効化する。
    例: task.js → task.abc12345.js （collectstatic 後にハッシュが更新される）
    """

    manifest_strict = False

    def url(self, name: str, force: bool = False) -> str:
        """デバッグ環境でもテンプレートと配信ファイルのハッシュを一致させる。"""
        return super().url(name, force=True)
