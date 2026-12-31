"""Create the demo workbook of the home page: five fictional shops, always the same content.

    python demo_magasins.py        writes frontend/public/demo/SheetForge_Demo_Magasins.xlsx
"""
from datetime import date
from pathlib import Path
from random import Random

from openpyxl import Workbook

DEST=Path(__file__).parent/"frontend"/"public"/"demo"/"SheetForge_Demo_Magasins.xlsx"
SHOPS=[("M01","Lyon","Sud-Est",260),("M02","Lille","Nord",180),("M03","Bordeaux","Sud-Ouest",145),
       ("M04","Nantes","Ouest",125),("M05","Strasbourg","Est",95)]
PRODUCTS=[("P01","Lampe de table","Luminaires",49),("P02","Suspension en rotin","Luminaires",89),("P03","Guirlande lumineuse","Luminaires",19),
          ("P04","Coussin en lin","Textile",25),("P05","Plaid en laine","Textile",59),("P06","Rideau occultant","Textile",39),
          ("P07","Assiette en grès","Table",12),("P08","Carafe en verre","Table",22),("P09","Lot de six verres","Table",29),
          ("P10","Bougie parfumée","Décoration",15),("P11","Miroir rond","Décoration",69),("P12","Vase en céramique","Décoration",35)]
MONTHS=[6,7,8,9,10,11]
# Sales grow everywhere, except in Bordeaux at the end: the question the demo leads to.
SEASON=[1,.92,.85,1.05,1.12,1.3]
BORDEAUX=[1,.95,.9,1,.8,.55]


def create_demo(dest):
    pick=Random(2026)
    wb=Workbook()
    shops=wb.active
    shops.title="Magasins"
    shops.append(["Code_Magasin","Magasin","Ville","Region","Surface_m2"])
    for code,city,region,size in SHOPS:
        shops.append([code,"Boutique "+city,city,region,size])
    products=wb.create_sheet("Produits")
    products.append(["Code_Produit","Produit","Categorie","Prix_Unitaire"])
    for product in PRODUCTS:
        products.append(product)

    sales=wb.create_sheet("Ventes")
    sales.append(["ID_Vente","Date","Code_Magasin","Code_Produit","Quantite","Montant"])
    lines=[]
    for i,month in enumerate(MONTHS):
        for code,city,_region,size in SHOPS:
            trend=(BORDEAUX if city=="Bordeaux" else SEASON)[i]
            for _ in range(round(size/3*trend)):
                product=pick.choice(PRODUCTS)
                quantity=pick.choice([1,1,1,2,2,3,4])
                lines.append((date(2026,month,pick.randint(1,30)),code,product[0],quantity,quantity*product[3]))
    for n,line in enumerate(sorted(lines),1):
        sales.append([f"V{n:04}",*line])

    stock=wb.create_sheet("Stocks")
    stock.append(["ID_Stock","Code_Magasin","Code_Produit","Quantite_Stock","Statut"])
    n=1
    for code,city,*_ in SHOPS:
        for product in PRODUCTS:
            n+=1
            left=pick.randint(0,9) if pick.random()<(.5 if city=="Bordeaux" else .15) else pick.randint(12,60)
            stock.append([f"S{n-1:03}",code,product[0],left,f'=IF(D{n}<10,"À commander","Suffisant")'])

    for sheet in wb:
        sheet.freeze_panes="A2"
        for column in "ABCDEF":
            sheet.column_dimensions[column].width=21
    for cell in sales["B"][1:]:
        cell.number_format="DD/MM/YYYY"
    wb.save(dest)


if __name__=="__main__":
    create_demo(DEST)
    print(DEST)
