"""実データを使わないメモの階層デモ。"""

from django.core.paginator import Paginator
from django.http import Http404, QueryDict

from .demo_data import get_memos_context
from .demo_records import DemoFolder


def get_directory_context(params: QueryDict) -> dict[str, object]:
    """フォルダーの例から指定された階層を表示する。"""
    source = get_memos_context()
    context: dict[str, object] = dict(source)
    folders = [
        DemoFolder(pk=1, name="仕事", parent_id=None),
        DemoFolder(pk=2, name="学習", parent_id=None),
        DemoFolder(pk=3, name="Python", parent_id=2),
    ]
    current = None
    if params.get("folder"):
        current = next((folder for folder in folders if str(folder.pk) == params["folder"]), None)
        if current is None:
            raise Http404
    memos = list(source["page_obj"])
    mapping = {3: folders[2], 5: folders[0]}
    for memo in memos:
        memo.folder = mapping.get(memo.id)
    search = params.get("search", "").strip()
    memos = (
        [memo for memo in memos if search.casefold() in (memo.title + memo.content).casefold()]
        if search
        else [memo for memo in memos if memo.folder == current]
    )
    type_filter = params.get("memo_type", "")
    favorite = params.get("favorite", "")
    if type_filter:
        memos = [memo for memo in memos if str(memo.memo_type.id) == type_filter]
    if favorite == "true":
        memos = [memo for memo in memos if memo.is_favorite]
    per_page = params.get("per_page", "20")
    per_page = int(per_page) if per_page in source["per_page_options"] else 20
    breadcrumbs = ([folders[1], current] if current.pk == 3 else [current]) if current else []
    context.update(
        current_folder=current,
        breadcrumbs=breadcrumbs,
        folders=[
            folder for folder in folders if folder.parent_id == (current.pk if current else None)
        ],
        page_obj=Paginator(memos, per_page).get_page(params.get("page")),
        search_query=search,
        memo_type_filter=type_filter,
        favorite_filter=favorite,
        per_page=per_page,
    )
    return context
