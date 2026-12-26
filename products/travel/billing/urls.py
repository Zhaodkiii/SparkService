from django.urls import include, path
from . import views as v
from .manage import ManageOffers, ManagePolicy, ManageCatalog
from .manage import ManagePackages, ManageCustomizationQuote
from .manage import ManageOperations, ManageCompensation
from .transactions import Transactions, PaymentDetail, UserAssets
from .operations_admin import ManageOperationDetail
from .sales_admin import SalesSettings
from .batch_pricing import BatchPricing

admin_urlpatterns = [
    path("content-offers/", ManageOffers.as_view()),
    path("content-offers/<uuid:pk>/<str:action>/", ManagePolicy.as_view()),
    path("customization-packages/", ManagePackages.as_view()),
    path("customizations/<uuid:pk>/quote/", ManageCustomizationQuote.as_view()),
    path("operations/", ManageOperations.as_view()),
    path("operations/<uuid:pk>/compensate/", ManageCompensation.as_view()),
    path("transactions/", Transactions.as_view()),
    path("transactions/<uuid:pk>/", PaymentDetail.as_view()),
    path("assets/<uuid:pk>/", UserAssets.as_view()),
    path("content-catalog/", ManageCatalog.as_view()),
    path("operations/<uuid:pk>/", ManageOperationDetail.as_view()),
    path("sales-settings/", SalesSettings.as_view()),
    path("batch-pricing/<str:action>/", BatchPricing.as_view()),
]

urlpatterns = [
    path("bootstrap/", v.Bootstrap.as_view()),
    path("wallet/", v.Wallet.as_view()),
    path("wallet/sync/", v.Wallet.as_view()),
    path("wallet/entries/", v.Entries.as_view()),
    path("recharge-products/", v.Products.as_view()),
    path("redemption-quotes/", v.Quotes.as_view()),
    path("redemptions/", v.Redemptions.as_view()),
    path("redemptions/<uuid:pk>/", v.Redemptions.as_view()),
    path("content-ownerships/", v.Ownerships.as_view()),
    path("revenuecat/webhook/", v.Webhook.as_view()),
    path("content-access/<str:kind>/<uuid:pk>/", v.ContentAccess.as_view()),
    path("customizations/<uuid:pk>/", v.CustomizationPayment.as_view()),
    path("sandbox-webhook/", v.SandboxWebhook.as_view()),
    path("membership/", v.Membership.as_view()),
    path("relay-webhook/", v.RelayWebhook.as_view()),
    path("subscription-bootstrap/", v.SubscriptionBootstrap.as_view()),
    # Retain the original wire paths for existing clients.
    path("manage/", include(admin_urlpatterns)),
]
