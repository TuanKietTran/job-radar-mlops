'''Base connector interface for Project Radar.

A connector fetches raw records from one source kind and
converts each record to a canonical opportunity dict.
The dict is passed to radar.opportunities.normalize.normalize
before storage, so to_opportunity returns pre-normalize keys.
'''

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Connector(ABC):
    '''One source kind. Subclasses set kind and description.'''

    kind: str = ''
    description: str = ''

    @abstractmethod
    def fetch(self, config: dict, http: Any) -> list[dict]:
        '''Fetch raw records. http is radar.connectors.http.Http.'''
        raise NotImplementedError

    @abstractmethod
    def to_opportunity(self, raw: dict, config: dict) -> dict:
        '''Convert one raw record to a canonical opportunity dict.'''
        raise NotImplementedError
