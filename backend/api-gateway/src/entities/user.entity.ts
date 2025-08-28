import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn, OneToMany } from 'typeorm';
import { Organization } from './organization.entity';
import { Project } from './project.entity';

@Entity('users')
export class User {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'org_id', type: 'uuid' })
    organizationId: string;

    @Column({ type: 'citext', unique: true })
    email: string;

    @Column({ type: 'text', default: 'maintainer' })
    role: string;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Organization, org => org.users)
    @JoinColumn({ name: 'org_id' })
    organization: Organization;

    @OneToMany(() => Project, project => project.createdBy)
    createdProjects: Project[];
}
