from .models import MaterialLibrary, ResourceBlob
from .public_assets import sign, visible


class Libraries:
    model = MaterialLibrary

    @staticmethod
    def available(pk):
        return visible().filter(pk=pk).exists()

    @staticmethod
    def cover(target):
        content = target.current.content if target.current_id else {}
        blob = (
            ResourceBlob.objects.filter(pk=content["cover"]).first()
            if content.get("cover")
            else None
        )
        return sign(blob.object_key) if blob else None
