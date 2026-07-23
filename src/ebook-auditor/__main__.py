"""Compatibilidade para executar ``python -m ebook-auditor``.

O nome público do projeto usa hífen; a implementação Python usa
``ebook_auditor``, pois hífens não são válidos em instruções ``import``.
"""

from ebook_auditor.cli import main


main()
