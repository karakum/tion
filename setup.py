from setuptools import setup
from os.path import join, dirname

setup(name='tion',
      version='1.32',
      description='Tion Magic Air API',
      url='http://github.com/karakum/tion',
      author='Andrey Shertsinger',
      author_email='andrey@shertsinger.ru',
      license='MIT',
      packages=['tion'],
      install_requires=['requests'],
      zip_safe=False,
      long_description=open(join(dirname(__file__), 'README.md')).read(),
      long_description_content_type="text/markdown"
      )
