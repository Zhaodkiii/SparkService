from django.shortcuts import get_object_or_404
from .models import FontAsset, FontFamily, FontDraft


class Fonts:
    model = FontFamily

    @staticmethod
    def available(pk):
        return FontFamily.objects.filter(
            pk=pk, active=True, current__isnull=False
        ).exists()

    @staticmethod
    def cover(target):
        from .storage import sign

        content = target.current.content if target.current_id else {}
        asset = (
            FontAsset.objects.filter(pk=content["cover"], family=target).first()
            if content.get("cover")
            else None
        )
        return sign(asset.object_key) if asset else None

    @staticmethod
    def publication_issues(pk):
        from .services import issues

        draft = FontDraft.objects.select_related("family").filter(family_id=pk).first()
        if not draft:
            return ["字体或字体草稿不存在，请先完善字体内容"]
        return issues(draft.family, draft.content, policy=False)[0]

    @staticmethod
    def access(request, pk):
        from .services import access

        return access(request, get_object_or_404(FontFamily, pk=pk))
