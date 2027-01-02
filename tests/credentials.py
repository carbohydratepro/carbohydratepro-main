"""ローカルテストの利用者にだけ使用する一時パスワード。"""

from secrets import token_urlsafe

FIXTURE_PASSWORD = token_urlsafe(24)
