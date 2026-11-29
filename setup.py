from setuptools import find_packages, setup

setup(
    name="pretix-checkout-assistant",
    version="0.1.1.dev0",
    description="Selbstsein booking assistant for ticket selection and checkout",
    packages=find_packages(exclude=["tests"]),
    include_package_data=True,
    package_data={"pretix_checkout_assistant": [
        "static/pretix_checkout_assistant/*.js",
        "static/pretix_checkout_assistant/*.css",
        "templates/pretix_checkout_assistant/*.html",
        "locale/*/LC_MESSAGES/*.mo",
        "locale/*/LC_MESSAGES/*.po",
    ]},
    install_requires=["pretix>=2026.8.4,<2026.10"],
    entry_points={"pretix.plugin": ["pretix_checkout_assistant=pretix_checkout_assistant:PretixPluginMeta"]},
)
