from typing import Literal
from pydantic import BaseModel, Field, model_validator, ConfigDict

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class DriverError(Exception):
    def __init__(self, code, message, *, outcome='not_started', retryable=False, hint=''):
        super().__init__(message)
        self.code, self.outcome, self.retryable, self.hint = code, outcome, retryable, hint

class Target(Strict):
    """Selects one page/window. Omit all fields when the app has a single window."""
    url: str | None = Field(None,description='Page URL, glob allowed, e.g. *index.html')
    title: str | None = Field(None,description='Window/document title, glob allowed')
    id: str | None = Field(None,description='Exact target id from the targets tool')

class Locator(Strict):
    """Give exactly one of ref, role (optionally with name), css or text. Must match one element unless index is set."""
    ref: str | None = Field(None,description='Reference from the latest snapshot, e.g. s1:d1:r10')
    role: str | None = Field(None,description='Role such as button, textbox, checkbox, combobox, link, heading')
    name: str | None = Field(None,description='Accessible name; only together with role')
    css: str | None = Field(None,description='CSS selector, e.g. #save')
    text: str | None = Field(None,description='Visible text or label of the innermost matching element')
    exact: bool = Field(True,description='False for case-insensitive substring match of name/text')
    scope: str | None = Field(None,description='CSS selector of a container to search within')
    index: int | None = Field(None, ge=0, description='Zero-based pick among several matches')
    @model_validator(mode='after')
    def check(self):
        if sum(v is not None for v in (self.ref,self.role,self.css,self.text)) != 1 or (self.name is not None and self.role is None):
            raise ValueError('Specify exactly one of ref, role, css, text; name requires role')
        return self

class Ready(Strict):
    bridge: bool = Field(True,description='Wait for window.pywebview.api; set false for apps without js_api')
    expression: str | None = Field(None,description='Extra JS readiness predicate; requires server flag --allow-js')

class ReloadConfig(Strict):
    mode: Literal['off','frontend','auto','external_hmr'] = Field('off',description='frontend: page reload on web file changes; auto: also restart the process on Python changes; external_hmr: only restart on Python changes')
    watch_roots: list[str] = Field(default_factory=lambda:['.'], max_length=16, description='Directories relative to the launch cwd')
    frontend_globs: list[str] = Field(default_factory=lambda:['*.html','*.css','*.js','*.mjs','*.svg','*.png','*.jpg','*.json'])
    restart_globs: list[str] = Field(default_factory=lambda:['*.py','*.toml'])
    exclude_globs: list[str] = Field(default_factory=list)
    debounce_ms: int = Field(500,ge=100,le=5000)
    busy_policy: Literal['defer'] = 'defer'
    safe_expression: str | None = None
    timeout: float = Field(30,gt=0,le=120)

class Condition(Strict):
    kind: Literal['ready','visible','hidden','text','value','checked','enabled','count','url','generation','epoch']
    locator: Locator | None = Field(None,description='Required for all kinds except ready, url, generation, epoch')
    expected: str | int | bool | None = Field(None,description='Expected text/value/url (string), count or minimum generation/epoch (integer), checked/enabled (boolean, default true)')
    exact: bool = Field(True,description='False for substring match of text, value or url')

class Interaction(Strict):
    action: Literal['hover','scroll','type','select']
    locator: Locator | None = Field(None,description='Required for hover and select; optional for scroll and type')
    text: str | None = Field(None,description='Text to type, or the option value for select')
    dx: int = Field(0,ge=-10000,le=10000)
    dy: int = Field(0,ge=-10000,le=10000)
