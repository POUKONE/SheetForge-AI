"""Generate a small, entirely synthetic SheetForge demo. Run from the repository root."""
from pathlib import Path
from openpyxl import Workbook


def create_demo(dest):
    wb=Workbook()
    sites=wb.active
    sites.title="Sites"
    sites.append(["Code_Site","Region","Responsable"])
    sites.append(["A01","Nord","Equipe A"])
    sites.append(["B02","Sud","Equipe B"])
    log=wb.create_sheet("Releves")
    log.append(["Site_ID","Date","Energie","Temperature","Alerte"])
    for i,(site,month,energy,temp) in enumerate([
        ("A01","2026-01",50,18),("B02","2026-01",30,21),
        ("A01","2026-02",20,15),("B02","2026-02",10,19)
    ],2):
        log.append([site,month,energy,temp,f'=IF(C{i}>30,"Au-dessus","Dans la limite")'])
    for sheet in wb:
        sheet.freeze_panes="A2"
        for col in "ABCDE":
            sheet.column_dimensions[col].width=19
    wb.save(dest)


if __name__=="__main__":
    path=Path.home()/"SheetForge_Demo_V6.xlsx"
    if path.exists():
        raise SystemExit(f"Le fichier existe deja. Aucun changement. {path}")
    create_demo(path)
    print(path)
