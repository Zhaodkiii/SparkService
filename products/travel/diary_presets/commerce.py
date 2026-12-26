from .models import Template


class Templates:
    model = Template

    @staticmethod
    def available(pk):
        return Template.objects.filter(
            pk=pk,
            active=True,
            audience="public",
            deleted_at__isnull=True,
            series__active=True,
            current__isnull=False,
        ).exists()

    @staticmethod
    def private_delivery(user, pk):
        from .access import delivered_versions

        return delivered_versions(user).filter(template_id=pk, template__active=True).exists()

    @staticmethod
    def cover(target):
        from .admin_support import preview

        content = target.current.snapshot if target.current_id else target.draft
        cover_id = content.get("manifest", {}).get("coverPageID")
        page = next(
            (
                p
                for p in content.get("pages", [])
                if p.get("data", {}).get("id") == cover_id
            ),
            None,
        )
        key = (
            content.get("keys", {}).get(page["data"]["preview"]["thumbnailPath"])
            if page
            else None
        )
        return preview(key) if key else None
