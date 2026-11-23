from html.parser import HTMLParser


class Rows(HTMLParser):
    """Rendered HTML table cells, preserving explicit columns and empty observations."""
    def __init__(self):
        super().__init__();self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,t,a):
        if t=='tr':self.row=[]
        if t in ('th','td') and self.row is not None:self.cell=[]
    def handle_data(self,d):
        if self.cell is not None:self.cell.append(d)
    def handle_endtag(self,t):
        if t in ('th','td') and self.cell is not None:
            self.row.append(' '.join(' '.join(self.cell).split()));self.cell=None
        if t=='tr' and self.row:self.rows.append(self.row);self.row=None
